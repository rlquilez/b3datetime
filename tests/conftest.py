"""Fixtures compartilhadas.

Duas armadilhas que motivam o desenho abaixo:

* **Relógio.** ``RedisCache`` chama ``datetime.now`` através de uma função injetada.
  Um monkeypatch em ``b3datetime.config.get_current_datetime`` passaria batido, porque a
  referência é capturada na construção. Por isso o relógio é injetado, não remendado.
* **`.env` local.** ``Settings(_env_file=None)`` é obrigatório: sem isso, um ``.env``
  na máquina do desenvolvedor muda o resultado da suíte.

Também registra os perfis do Hypothesis (``tests/property``), escolhidos por
``HYPOTHESIS_PROFILE``:

* ``dev`` (padrão): 100 exemplos — rápido no ciclo local;
* ``ci``: 500 exemplos, sem ``deadline`` (runner compartilhado tem latência variável) e
  com o ``@reproduce_failure`` impresso; a semente vem de ``--hypothesis-seed`` no CI, então
  um re-run reproduz o mesmo resultado e cada commit explora entradas novas;
* ``mutation``: 25 exemplos, determinístico e sem banco de exemplos — na mutação o
  mesmo mutante precisa ser julgado sempre da mesma forma.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from zoneinfo import ZoneInfo

import fakeredis.aioredis
import httpx
import pytest
import redis.asyncio as aioredis
from fastapi import FastAPI
from hypothesis import settings as hipotese

from b3datetime.config import Settings
from b3datetime.main import create_app
from b3datetime.services.calendar_service import TradingCalendar
from b3datetime.services.redis_service import RedisService
from tests.factories import make_calendar

hipotese.register_profile("dev", max_examples=100)
hipotese.register_profile("ci", max_examples=500, deadline=None, print_blob=True)
hipotese.register_profile(
    "mutation", max_examples=25, derandomize=True, database=None, deadline=None
)
hipotese.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "dev"))

TZ = ZoneInfo("America/Sao_Paulo")

# Prefixo com que a API é publicada atrás do Kong.
PREFIX = "/b3datetime"


@dataclass(frozen=True)
class ProxyMode:
    """Como o proxy entrega a requisição ao app.

    ``root_path`` é o valor de ROOT_PATH; ``strip_path`` diz se o proxy remove o
    prefixo de ``path`` antes de encaminhar (o padrão do Kong).
    """

    root_path: str
    strip_path: bool

    def upstream(self, public_path: str) -> str:
        """Caminho que chega ao app para um caminho público (o que o Kong encaminha)."""
        if self.root_path and self.strip_path:
            return public_path[len(self.root_path) :] or "/"
        return public_path


PROXY_MODES = [
    pytest.param(ProxyMode("", False), id="sem-proxy"),
    pytest.param(ProxyMode(PREFIX, True), id="kong-strip_path-true"),
    pytest.param(ProxyMode(PREFIX, False), id="kong-strip_path-false"),
]


class FakeClock:
    """Relógio controlável, com fuso igual ao da aplicação."""

    def __init__(self, start: datetime | None = None) -> None:
        self._now = start or datetime(2024, 1, 15, 10, 30, tzinfo=TZ)

    def __call__(self) -> datetime:
        return self._now

    def now(self) -> datetime:
        return self._now

    def advance(self, seconds: float) -> None:
        """Avança o tempo REAL: soma em UTC e volta ao fuso, para atravessar o horário de verão
        como o relógio de verdade (somar direto no datetime local soma relógio de parede)."""
        tz = self._now.tzinfo
        self._now = (self._now.astimezone(UTC) + timedelta(seconds=seconds)).astimezone(tz)


def as_redis(duble: object) -> aioredis.Redis:
    """Apresenta um dublê de teste como o cliente Redis que o ``RedisService`` espera.

    O serviço só usa ``mget``/``get``/``ping``/``aclose``; os dublês implementam esse
    subconjunto. O ``cast`` deixa isso explícito em um lugar, em vez de um
    ``# type: ignore`` em cada teste.
    """
    return cast("aioredis.Redis", duble)


class SpyRedis:
    """Encapsula um cliente fake contando as chamadas, para provar o MGET único."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.calls: dict[str, int] = {"mget": 0, "get": 0, "ping": 0}

    async def mget(self, keys: list[str]) -> list[str | None]:
        self.calls["mget"] += 1
        return cast("list[str | None]", await self._inner.mget(keys))

    async def get(self, key: str) -> str | None:
        self.calls["get"] += 1
        return cast("str | None", await self._inner.get(key))

    async def ping(self) -> bool:
        self.calls["ping"] += 1
        return bool(await self._inner.ping())

    async def aclose(self) -> None:
        await self._inner.aclose()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings() -> Settings:
    # _env_file=None isola a suíte de um .env local.
    return Settings(_env_file=None)


@pytest.fixture
def fake_server() -> fakeredis.FakeServer:
    """Servidor fake; alterne ``.connected`` para simular queda e retorno do Redis."""
    return fakeredis.FakeServer()


@pytest.fixture
async def fake_redis(
    fake_server: fakeredis.FakeServer,
) -> AsyncIterator[fakeredis.aioredis.FakeRedis]:
    client = fakeredis.aioredis.FakeRedis(server=fake_server, decode_responses=True)
    yield client
    await client.aclose()


@pytest.fixture
async def seeded_redis(
    fake_redis: fakeredis.aioredis.FakeRedis, settings: Settings
) -> fakeredis.aioredis.FakeRedis:
    await fake_redis.set(settings.redis_key_open, "10:00")
    await fake_redis.set(settings.redis_key_close, "18:00")
    return fake_redis


@pytest.fixture
def redis_service(
    settings: Settings, seeded_redis: fakeredis.aioredis.FakeRedis, clock: FakeClock
) -> RedisService:
    return RedisService(settings, client_factory=lambda: seeded_redis, now_fn=clock)


@pytest.fixture
def empty_redis_service(
    settings: Settings, fake_redis: fakeredis.aioredis.FakeRedis, clock: FakeClock
) -> RedisService:
    """Serviço apontando para um Redis no ar mas sem as chaves semeadas."""
    return RedisService(settings, client_factory=lambda: fake_redis, now_fn=clock)


@pytest.fixture(scope="session")
def test_calendar() -> TradingCalendar:
    """Calendário sintético de 2024. Não constrói nada do exchange_calendars."""
    return make_calendar()


def build_app(
    settings: Settings, redis_service: RedisService, calendar: TradingCalendar | None
) -> FastAPI:
    """App com o estado já populado — sem lifespan, portanto sem I/O.

    O ``openapi()`` aquece as rotas. O FastAPI (>= 0.163) só resolve as anotações dos
    parâmetros no primeiro uso. Se esse uso cai dentro de um ``freeze_time``, o freezegun já
    trocou ``datetime.date`` por ``FakeDate`` em todo módulo carregado, e a rota com
    ``start: date`` não monta mais (``FastAPIError: Invalid args for response field``, #104).
    """
    application = create_app(settings)
    application.state.redis_service = redis_service
    application.state.calendar = calendar
    application.openapi()
    return application


@pytest.fixture
def app(settings: Settings, redis_service: RedisService, test_calendar: TradingCalendar) -> FastAPI:
    return build_app(settings, redis_service, test_calendar)


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture(params=PROXY_MODES)
def proxy_mode(request: pytest.FixtureRequest) -> ProxyMode:
    return request.param  # type: ignore[no-any-return]


@pytest.fixture
def proxied_app(
    proxy_mode: ProxyMode,
    settings: Settings,
    redis_service: RedisService,
    test_calendar: TradingCalendar,
) -> FastAPI:
    """App configurado com o ROOT_PATH do modo de proxy corrente."""
    prefixed = settings.model_copy(update={"root_path": proxy_mode.root_path})
    return build_app(prefixed, redis_service, test_calendar)


@pytest.fixture
async def proxied_client(
    proxied_app: FastAPI, proxy_mode: ProxyMode
) -> AsyncIterator[httpx.AsyncClient]:
    """Cliente que entrega ao app o que o proxy entregaria.

    ``root_path`` no transporte espelha o que o servidor ASGI informa; com ROOT_PATH
    definido, o ``RootPathPrefixMiddleware`` sobrescreve o valor de qualquer forma.
    """
    transport = httpx.ASGITransport(app=proxied_app, root_path=proxy_mode.root_path)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.fixture
def make_client() -> Any:
    """Fábrica de clientes para testes que precisam customizar o estado do app."""

    def _factory(application: FastAPI) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://test"
        )

    return _factory
