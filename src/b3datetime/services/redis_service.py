"""Acesso ao Redis com cache local de fallback.

Pontos de projeto que existem por causa de defeitos concretos:

* O cliente é ``redis.asyncio``. O cliente síncrono chamado de ``async def`` congelava
  o event loop inteiro por até ``socket_timeout`` a cada requisição.
* ``__init__`` não faz I/O, e o cliente **nunca** é anulado. A versão anterior
  descartava o cliente quando o ping inicial falhava, e como a inicialização só
  acontecia no construtor, a API respondia 503 para sempre mesmo depois de o Redis
  voltar — só um restart resolvia.
* ``get_trading_hours`` usa um único ``MGET``. Duas leituras sequenciais, além de
  dobrarem a latência, não eram atômicas: um escritor concorrente podia produzir uma
  resposta com o ``open`` de ontem e o ``close`` de hoje.
* Ausência de chave e indisponibilidade do Redis são causas distintas, e produzem
  status HTTP distintos (404 e 503). Colapsar as duas fazia a API afirmar "Redis
  indisponível" quando o Redis estava no ar e faltava apenas um ``SET``.
"""

# Imports preguiçosos (PEP 810): o cliente só nasce no lifespan (#118). Forma compatível,
# como em calendar_service.py.
__lazy_modules__ = ["redis.asyncio", "redis.exceptions"]

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from b3datetime.config import Settings, get_current_datetime

logger = logging.getLogger(__name__)

NowFn = Callable[[], datetime]
ClientFactory = Callable[[], "aioredis.Redis"]


def _segundos_entre(inicio: datetime, fim: datetime) -> float:
    """Tempo REAL decorrido entre dois instantes, em segundos.

    Subtrair dois ``datetime`` com a mesma ``ZoneInfo`` dá a diferença de relógio de
    parede: na volta do horário de verão, 2 h reais viram 1 h (e o contrário na ida).
    ``timestamp()`` é o instante em segundos desde a época (UTC): a conta é feita sobre
    instantes, não sobre relógios.
    """
    return fim.timestamp() - inicio.timestamp()


def _as_str(value: bytes | str | None, key: str) -> str | None:
    """Normaliza um valor lido do Redis para ``str``.

    O cliente é criado com ``decode_responses=True``, então na prática já vem
    ``str`` — mas isso é uma opção de runtime que o tipo não expressa, e um cliente
    injetado (em teste ou por configuração) pode devolver ``bytes``. Decodificar
    aqui evita que um ``bytes`` vaze para a resposta como ``b'10:00'``. Bytes que não
    são UTF-8 são um valor inválido do upstream (502), não um erro interno (500).
    """
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")  # pragma: no mutate - "UTF-8" é equivalente
        except UnicodeDecodeError as exc:
            raise InvalidUpstreamValueError("valor não é UTF-8", key=key) from exc
    return value


class KeyNotFoundError(LookupError):
    """A chave não existe no Redis, que está disponível."""

    def __init__(self, key: str) -> None:
        self.key = key
        super().__init__(f"Chave '{key}' não encontrada no Redis")


class InvalidUpstreamValueError(ValueError):
    """O Redis respondeu, mas com um valor fora do contrato (não é UTF-8, não é HH:MM).

    É a única origem do 502: a falha é do upstream, não do cliente nem da API. Antes o
    502 vinha de qualquer ``pydantic.ValidationError`` — inclusive de bugs internos.
    """

    def __init__(self, reason: str, *, key: str | None = None) -> None:
        self.key = key
        self.reason = reason
        super().__init__(f"Valor inválido no Redis ({key or 'chave desconhecida'}): {reason}")


class RedisUnavailableError(RuntimeError):
    """O Redis está indisponível e não há valor utilizável em cache."""

    def __init__(
        self, message: str, *, key: str | None = None, cache_age: float | None = None
    ) -> None:
        self.key = key
        self.cache_age = cache_age
        super().__init__(message)


@dataclass(slots=True)
class RedisStats:
    """Contadores de eventos do Redis desde o arranque, lidos por ``GET /metrics``.

    Inteiros simples: o ``prometheus_client`` fica confinado a ``b3datetime.metrics`` e não
    entra nos serviços. Contam só o que o ``/v1/health`` não mostra, que é o histórico.
    """

    # Tentativas reais de (re)conexão: as barradas pelo throttle não contam.
    connections_succeeded: int = 0
    connections_failed: int = 0
    # MGET que falhou com erro do Redis ou de rede (o Redis estava "conectado").
    read_errors: int = 0
    # Leituras resolvidas pelo cache local com o Redis fora: servida, expirada ou ausente.
    fallbacks_served: int = 0
    fallbacks_expired: int = 0
    fallbacks_missing: int = 0


class RedisCache:
    """Cache em memória com timestamp por chave."""

    def __init__(self, now_fn: NowFn) -> None:
        self._entries: dict[str, tuple[str, datetime]] = {}
        self._now: NowFn = now_fn

    def set(self, key: str, value: str) -> None:
        self._entries[key] = (value, self._now())

    def get_with_age(self, key: str) -> tuple[str, float] | None:
        """Valor e idade (em segundos) da entrada, numa leitura só; ``None`` se ausente."""
        entry = self._entries.get(key)
        if entry is None:
            return None
        return entry[0], _segundos_entre(entry[1], self._now())

    def get_value(self, key: str) -> str | None:
        entry = self._entries.get(key)
        return entry[0] if entry is not None else None

    def get_age_seconds(self, key: str) -> float | None:
        """Idade da entrada em segundos, ou ``None`` se a chave não está em cache.

        ``None`` significa "não há cache"; ``0.0`` significa "cache recém-escrito".
        Confundir os dois — o que acontecia com ``int(age) if age else None`` — fazia
        um cache recém-populado ser reportado como ausente.
        """
        entry = self._entries.get(key)
        if entry is None:
            return None
        return _segundos_entre(entry[1], self._now())

    def is_expired(self, key: str, ttl_seconds: int) -> bool:
        age = self.get_age_seconds(key)
        if age is None:
            return True
        return age > ttl_seconds


class RedisService:
    """Leitura dos horários de negociação, com fallback para cache local."""

    def __init__(
        self,
        settings: Settings,
        *,
        client_factory: ClientFactory | None = None,
        now_fn: NowFn | None = None,
    ) -> None:
        self._settings = settings
        self._now: NowFn = now_fn or (lambda: get_current_datetime(settings.tz))
        self._client_factory: ClientFactory = client_factory or self._default_client_factory
        self._client: aioredis.Redis | None = None
        self._last_connect_attempt: datetime | None = None
        self._connect_lock = asyncio.Lock()
        self.local_cache = RedisCache(now_fn=self._now)
        self.stats = RedisStats()

    # --- ciclo de vida -----------------------------------------------------

    def _default_client_factory(self) -> aioredis.Redis:
        timeout = self._settings.redis_socket_timeout_seconds
        return aioredis.from_url(
            self._settings.redis_url,
            decode_responses=True,
            socket_connect_timeout=timeout,
            socket_timeout=timeout,
        )

    async def connect(self) -> None:
        """Tenta estabelecer a conexão. Falha é logada, não propagada."""
        await self._ensure_client()

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is None:
            return
        try:
            await client.aclose()
        except (RedisError, OSError) as exc:
            logger.warning("Erro ao fechar a conexão com o Redis: %s", exc)

    async def _ensure_client(self) -> aioredis.Redis | None:
        """Devolve um cliente utilizável, reconectando com throttle quando preciso."""
        if self._client is not None:
            return self._client

        async with self._connect_lock:
            # Double-checked: outra corrotina pode ter conectado enquanto esta esperava o
            # lock. O mypy estreita `_client` para None pela checagem de cima e não sabe
            # que o `await` do lock cede o controle.
            if self._client is not None:
                return self._client  # type: ignore[unreachable]

            # Throttle: sem isso, cada requisição com o Redis fora dispararia uma
            # tentativa de conexão, com o custo de socket_connect_timeout embutido.
            now = self._now()
            interval = self._settings.redis_reconnect_interval_seconds
            if self._last_connect_attempt is not None:
                elapsed = _segundos_entre(self._last_connect_attempt, now)
                if elapsed < interval:
                    return None
            self._last_connect_attempt = now

            try:
                client = self._client_factory()
                await client.ping()
            except (RedisError, OSError) as exc:
                self.stats.connections_failed += 1
                # warning e não exception: com o Redis fora isto se repete a cada
                # intervalo de reconexão, e o traceback completo seria só ruído.
                logger.warning(
                    "Falha ao conectar no Redis (%s): %s", self._settings.redis_url_safe, exc
                )
                return None

            self.stats.connections_succeeded += 1
            logger.info("Conexão com o Redis estabelecida: %s", self._settings.redis_url_safe)
            self._client = client
            return client

    # --- leitura -----------------------------------------------------------

    async def _fetch(self, keys: list[str]) -> list[str | None] | None:
        """Lê as chaves num único MGET. ``None`` indica Redis indisponível.

        O retorno distingue "chave ausente" (elemento ``None`` na lista) de "Redis
        indisponível" (retorno ``None``), que é o que permite responder 404 e 503
        conforme a causa real.
        """
        client = await self._ensure_client()
        if client is None:
            return None
        try:
            values = await client.mget(keys)
        except UnicodeDecodeError as exc:
            # Com decode_responses=True, é o próprio redis-py que decodifica e levanta:
            # o Redis está no ar, mas guarda bytes que não são UTF-8.
            raise InvalidUpstreamValueError("valor não é UTF-8") from exc
        except RedisError, OSError:
            self.stats.read_errors += 1
            logger.exception("Erro ao ler %s no Redis", keys)
            # O cliente é preservado: o pool do redis-py reconecta sozinho na próxima
            # chamada. Anulá-lo era o que travava a API em 503 permanente.
            return None

        decoded: list[str | None] = []
        for key, raw in zip(keys, values, strict=True):
            value = _as_str(raw, key)
            if value is not None:
                self.local_cache.set(key, value)
            decoded.append(value)
        return decoded

    def _fallback(self, key: str) -> str:
        """Valor de cache local, ou exceção explicando por que não há resposta."""
        entry = self.local_cache.get_with_age(key)
        if entry is None:
            self.stats.fallbacks_missing += 1
            raise RedisUnavailableError("Redis indisponível e nenhum valor em cache local", key=key)
        cached, age = entry
        # Estrito: com a idade exatamente igual ao TTL o cache ainda serve.
        if age > self._settings.cache_ttl_seconds:
            self.stats.fallbacks_expired += 1
            raise RedisUnavailableError(
                f"Redis indisponível há mais de {self._settings.cache_ttl_seconds}s",
                key=key,
                cache_age=age,
            )
        self.stats.fallbacks_served += 1
        logger.warning("Usando cache local para a chave '%s' (idade: %ds)", key, int(age))
        return cached

    async def get_values(self, keys: list[str]) -> list[str]:
        """Valores das chaves, com fallback para cache local.

        Levanta `KeyNotFoundError` se o Redis está no ar e a chave não existe, e
        `RedisUnavailableError` se o Redis está fora e o cache não serve.
        """
        values = await self._fetch(keys)
        if values is None:
            return [self._fallback(key) for key in keys]

        out: list[str] = []
        # strict=True é defesa: `values` sempre tem uma posição por chave (o _fetch já
        # reprova um MGET de tamanho errado), então trocar o strict não muda nada.
        for key, value in zip(keys, values, strict=True):  # pragma: no mutate
            # `is not None`, e não truthiness: uma chave contendo string vazia é um
            # valor legítimo. Tratá-la como ausente fazia um Redis saudável virar 503.
            if value is None:
                raise KeyNotFoundError(key)
            out.append(value)
        return out

    async def get_value(self, key: str) -> str:
        return (await self.get_values([key]))[0]

    async def get_trading_hours(self) -> tuple[str, str]:
        """Horários de abertura e fechamento, lidos atomicamente num único MGET."""
        values = await self.get_values(
            [self._settings.redis_key_open, self._settings.redis_key_close]
        )
        return values[0], values[1]

    async def get_open_time(self) -> str:
        return await self.get_value(self._settings.redis_key_open)

    async def get_close_time(self) -> str:
        return await self.get_value(self._settings.redis_key_close)

    # --- diagnóstico -------------------------------------------------------

    async def is_connected(self) -> bool:
        # _ensure_client, e não apenas a leitura de self._client: sem isso, o health
        # reportaria "disconnected" indefinidamente após uma queda, mesmo com o Redis
        # de volta e com /v1/hours já reconectando. Como orquestradores fazem poll no
        # health, é ele que dispara a reconexão na prática. A tentativa vem throttled.
        client = await self._ensure_client()
        if client is None:
            return False
        try:
            await client.ping()
        except (RedisError, OSError) as exc:
            # Logado: engolir silenciosamente tornava uma indisponibilidade
            # indepurável, já que /v1/health só dizia "disconnected".
            logger.warning("Ping ao Redis falhou: %s", exc)
            return False
        return True

    async def get_cache_status(self) -> dict[str, object]:
        ttl = self._settings.cache_ttl_seconds
        open_key = self._settings.redis_key_open
        close_key = self._settings.redis_key_close
        open_age = self.local_cache.get_age_seconds(open_key)
        close_age = self.local_cache.get_age_seconds(close_key)
        return {
            "redis_connected": await self.is_connected(),
            # `is not None`: idade 0.0 é um cache válido recém-escrito, não ausência.
            "open_cache_age_seconds": int(open_age) if open_age is not None else None,
            "close_cache_age_seconds": int(close_age) if close_age is not None else None,
            "open_cache_expired": self.local_cache.is_expired(open_key, ttl),
            "close_cache_expired": self.local_cache.is_expired(close_key, ttl),
            "cache_ttl_seconds": ttl,
        }
