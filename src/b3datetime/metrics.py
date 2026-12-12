"""Métricas da aplicação no formato do Prometheus, servidas em ``GET /metrics``.

Único módulo que importa ``prometheus_client`` (contrato ``prometheus-so-nas-metricas`` do
import-linter), e folha: não importa nada do pacote. O catálogo completo, com a semântica
de cada série, está em ``docs/METRICAS.md``; ``tests/unit/test_metrics.py`` exige que ele
bata 1:1 com o que é exposto.

Decisões que existem por motivos concretos:

* **Registry por aplicação**, nunca o ``REGISTRY`` global do cliente: cada ``create_app()``
  tem as suas séries. Os testes não vazam contagens entre si, e o import não registra nada.
  (O próprio ``prometheus_client`` cria coletores globais ao ser importado e lê
  ``/proc/stat`` nesse momento. É leitura local, fora do diretório de trabalho, e a
  aplicação não usa aquele registry.)
* **Rótulos de cardinalidade limitada.** A rota é o *template* casado pelo roteador
  (``/v1/hours``, ``/static``), nunca o caminho cru. Um caminho sem rota vira
  ``<unmatched>``, e um método fora da lista vira ``OTHER``. Sem isso, qualquer varredura
  na URL pública criaria uma série nova por caminho e por método inventado.
* **O estado das dependências é um retrato**, montado a cada coleta pelo handler (que
  pode fazer ``await``) e entregue aqui pronto. ``collect()`` do Prometheus é síncrono, e
  um coletor que consultasse o Redis travaria o event loop.
* **Coletores do processo** (``process_*``, ``python_*``) leem ``/proc`` e são
  registrados no ``lifespan``, não em ``create_app()``, que não faz I/O.
"""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from time import perf_counter
from typing import Final

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    Info,
    disable_created_metrics,
)
from prometheus_client.exposition import choose_encoder
from prometheus_client.gc_collector import GCCollector
from prometheus_client.metrics_core import CounterMetricFamily, GaugeMetricFamily, Metric
from prometheus_client.platform_collector import PlatformCollector
from prometheus_client.process_collector import ProcessCollector
from prometheus_client.registry import Collector
from starlette.types import ASGIApp, Message, Receive, Scope, Send

PREFIX: Final = "b3datetime"
# Unidade das séries em segundos, declarada no `# UNIT` do OpenMetrics.
SECONDS: Final = "seconds"

# --- Autenticação ----------------------------------------------------------------------

TOKEN_MIN_LENGTH: Final = 32
# b64token da RFC 6750 (seção 2.1): o que cabe num header `Authorization: Bearer` sem
# escape. Um token fora disso não chegaria intacto, então o endpoint nem é ligado.
_B64TOKEN = re.compile(r"[A-Za-z0-9\-._~+/]+=*")
BEARER_CHALLENGE: Final = 'Bearer realm="metrics"'


def token_problem(token: str) -> str | None:
    """Por que o ``METRICS_TOKEN`` não serve, ou ``None`` se serve. Nunca cita o valor."""
    if len(token) < TOKEN_MIN_LENGTH:
        return f"tem menos de {TOKEN_MIN_LENGTH} caracteres"
    if _B64TOKEN.fullmatch(token) is None:
        return "tem caractere fora do b64token da RFC 6750 (A-Z a-z 0-9 - . _ ~ + / e = no fim)"
    return None


def effective_token(raw: str | None) -> str | None:
    """O token que o endpoint exige; ``None`` quando ele fica desligado (ausente ou inválido)."""
    if not raw or token_problem(raw) is not None:
        return None
    return raw


def is_authorized(authorization: str | None, expected: str) -> bool:
    """``Authorization: Bearer <token>`` com exatamente o token esperado?

    O esquema não diferencia caixa (RFC 7235) e admite mais de um espaço antes da
    credencial. A comparação é em tempo constante: o tempo de resposta não revela quantos
    caracteres do início estão certos. O ``encode`` estrito não levanta: o Starlette
    decodifica os headers em latin-1, e o token esperado já passou por ``token_problem``.
    """
    if authorization is None:
        return False
    scheme, _, credential = authorization.strip().partition(" ")
    if scheme.lower() != "bearer":
        return False
    return secrets.compare_digest(credential.strip().encode(), expected.encode())


# --- Retrato das dependências ----------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CalendarState:
    """Calendário carregado: sessões e janela coberta, em segundos desde a época."""

    sessions: int
    coverage_start: float | None
    coverage_end: float | None


@dataclass(frozen=True, slots=True)
class DependencyState:
    """Estado do Redis, do cache e do calendário no instante da coleta."""

    redis_up: bool
    # Idade do cache local por campo ("open", "close"); None = nunca populado.
    cache_age: Mapping[str, float | None]
    cache_ttl_seconds: int
    # Contadores acumulados do RedisService, por resultado.
    connection_attempts: Mapping[str, int]
    read_errors: int
    cache_fallbacks: Mapping[str, int]
    calendar: CalendarState | None = None


def _gauge(nome: str, ajuda: str, valor: float, unidade: str = "") -> GaugeMetricFamily:
    return GaugeMetricFamily(f"{PREFIX}_{nome}", ajuda, value=valor, unit=unidade)


def _rotulado(
    familia: CounterMetricFamily | GaugeMetricFamily, rotulos: Mapping[str, float | None]
) -> CounterMetricFamily | GaugeMetricFamily:
    """Uma amostra por rótulo, em ordem estável; rótulo com valor ``None`` não vira série."""
    for valor_do_rotulo, valor in sorted(rotulos.items()):
        if valor is not None:
            familia.add_metric([valor_do_rotulo], valor)
    return familia


def _series_do_estado(estado: DependencyState) -> Iterator[Metric]:
    """As séries que vêm do retrato, na ordem do catálogo de ``docs/METRICAS.md``."""
    yield _gauge(
        "redis_up", "1 se o ping ao Redis respondeu nesta coleta, 0 se não.", float(estado.redis_up)
    )
    yield _rotulado(
        CounterMetricFamily(
            f"{PREFIX}_redis_connection_attempts",
            "Tentativas de (re)conexão ao Redis desde o arranque, por resultado.",
            labels=["result"],
        ),
        estado.connection_attempts,
    )
    yield CounterMetricFamily(
        f"{PREFIX}_redis_read_errors",
        "Leituras (MGET) que falharam com erro do Redis ou de rede desde o arranque.",
        value=estado.read_errors,
    )
    yield _rotulado(
        CounterMetricFamily(
            f"{PREFIX}_cache_fallbacks",
            "Leituras resolvidas pelo cache local com o Redis fora, por resultado.",
            labels=["result"],
        ),
        estado.cache_fallbacks,
    )
    yield _rotulado(
        GaugeMetricFamily(
            f"{PREFIX}_cache_age_seconds",
            "Idade do cache local dos horários; sem série enquanto o campo nunca foi lido.",
            labels=["field"],
            unit=SECONDS,
        ),
        estado.cache_age,
    )
    yield _gauge(
        "cache_ttl_seconds",
        "Validade do cache local (CACHE_TTL_SECONDS).",
        estado.cache_ttl_seconds,
        SECONDS,
    )
    calendario = estado.calendar
    yield _gauge(
        "calendar_up",
        "1 se o calendário de negociação foi construído, 0 se não.",
        float(calendario is not None),
    )
    if calendario is None:
        return
    yield _gauge(
        "calendar_sessions", "Sessões de negociação carregadas no calendário.", calendario.sessions
    )
    for ponta, valor in (("start", calendario.coverage_start), ("end", calendario.coverage_end)):
        if valor is not None:
            yield _gauge(
                f"calendar_coverage_{ponta}_timestamp_seconds",
                f"{'Início' if ponta == 'start' else 'Fim'} da janela coberta pelo calendário "
                "(meia-noite do dia, no fuso das settings).",
                valor,
                SECONDS,
            )


@dataclass(frozen=True, slots=True)
class _Composto(Collector):
    """Junta o registry com as séries do retrato, para o encoder enxergar um só coletor.

    O retrato vai por parâmetro, e não por um atributo que o handler mudaria antes de
    exportar: duas coletas simultâneas nunca enxergam o retrato uma da outra.
    """

    registry: CollectorRegistry
    estado: DependencyState

    def collect(self) -> Iterable[Metric]:
        yield from self.registry.collect()
        yield from _series_do_estado(self.estado)


# --- Métricas HTTP e de build ----------------------------------------------------------

UNMATCHED_ROUTE: Final = "<unmatched>"
OTHER_METHOD: Final = "OTHER"
_METODOS: Final = frozenset(
    {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"}
)
# De 5 ms a 10 s. Medido no k6 (#71): o pior caso da API custa de 3 a 8 ms, e o p95 exigido é
# 250 ms. Os baldes de baixo separam o normal; os de cima mostram travamento.
# Rótulos das séries HTTP: o histograma não leva o status (a contagem por status já está
# no contador, e o histograma multiplicaria os baldes por cada código).
HTTP_LABELS: Final = ("method", "route")
LATENCY_BUCKETS: Final = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def route_label(scope: Scope) -> str:
    """O template da rota casada, lido do scope depois do atendimento.

    Rota de API: o ``APIRoute`` grava a si mesmo em ``scope["route"]``. ``Mount`` (os
    assets em ``/static``): o roteador do FastAPI não grava ``scope["route"]``, mas o
    ``Mount`` do Starlette passa o trecho casado de ``path`` para ``root_path`` e guarda a
    raiz anterior em ``app_root_path``. A diferença entre os dois é o prefixo do mount.
    Nenhum dos dois: o caminho não casou com nada.
    """
    caminho = getattr(scope.get("route"), "path", None)
    if isinstance(caminho, str):
        return caminho
    raiz_da_app = scope.get("app_root_path")
    raiz: str = scope.get("root_path", "")  # pragma: no mutate - None também não casa abaixo
    if isinstance(raiz_da_app, str) and raiz.startswith(raiz_da_app) and raiz != raiz_da_app:
        return raiz[len(raiz_da_app) :]
    return UNMATCHED_ROUTE


def method_label(method: str) -> str:
    """O método HTTP, ou ``OTHER`` para um método inventado."""
    return method if method in _METODOS else OTHER_METHOD


@dataclass(slots=True)
class AppMetrics:
    """Registry e séries de uma instância da aplicação (``app.state.metrics``)."""

    version: str
    build: str
    registry: CollectorRegistry = field(init=False)
    requests: Counter = field(init=False)
    duration: Histogram = field(init=False)
    in_progress: Gauge = field(init=False)
    _runtime_registered: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        # Sem as séries `*_created`: no formato de texto clássico cada contador e cada
        # histograma ganhariam uma série gêmea com o instante de criação, dobrando a
        # cardinalidade sem servir a nenhum painel. É uma chave global do cliente;
        # idempotente, e a aplicação não usa outro registry. (Sem anotação de tipos no
        # prometheus_client 0.26, daí o ignore específico.)
        disable_created_metrics()  # type: ignore[no-untyped-call]
        self.registry = CollectorRegistry()
        Info(
            f"{PREFIX}_build", "Versão (SemVer) e commit (SHA) em execução.", registry=self.registry
        ).info({"version": self.version, "build": self.build})
        self.requests = Counter(
            f"{PREFIX}_http_requests",
            "Requisições HTTP atendidas, por método, template de rota e status.",
            [*HTTP_LABELS, "status"],
            registry=self.registry,
        )
        self.duration = Histogram(
            f"{PREFIX}_http_request_duration_seconds",
            "Tempo de atendimento das requisições HTTP, por método e template de rota.",
            HTTP_LABELS,
            buckets=LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.in_progress = Gauge(
            f"{PREFIX}_http_requests_in_progress",
            "Requisições HTTP em atendimento agora (a própria coleta conta).",
            registry=self.registry,
        )

    def register_runtime_collectors(self) -> None:
        """``process_*`` (de ``/proc``), ``python_info`` e ``python_gc_*``. Idempotente.

        Chamado no ``lifespan``: o ``ProcessCollector`` lê ``/proc/stat`` já ao ser
        construído, e ``create_app()`` não faz I/O. Fora do Linux, sem ``/proc``, as séries
        ``process_*`` simplesmente não aparecem.
        """
        if self._runtime_registered:
            return
        ProcessCollector(registry=self.registry)
        PlatformCollector(registry=self.registry)
        GCCollector(registry=self.registry)
        self._runtime_registered = True

    def observe(self, method: str, route: str, status: int, seconds: float) -> None:
        """Conta uma requisição atendida."""
        metodo = method_label(method)
        self.requests.labels(metodo, route, str(status)).inc()
        self.duration.labels(metodo, route).observe(seconds)

    def export(self, state: DependencyState, accept: str) -> tuple[bytes, str]:
        """Corpo e ``Content-Type`` da coleta, negociados pelo ``Accept``.

        Sem ``Accept`` (``""``, como o ``curl``), o formato de texto clássico ``0.0.4``. O
        Prometheus pede OpenMetrics, e a negociação é a do próprio cliente oficial
        (``choose_encoder``).
        """
        encoder, content_type = choose_encoder(accept)
        return encoder(_Composto(self.registry, state)), content_type


class MetricsMiddleware:
    """Conta e cronometra cada requisição HTTP. ASGI puro: sem ``BaseHTTPMiddleware``.

    O status é o do ``http.response.start``. Se a aplicação levanta antes de responder, o
    ``ServerErrorMiddleware`` (mais externo) vai responder 500, e é 500 que se conta.
    """

    def __init__(self, app: ASGIApp, metrics: AppMetrics) -> None:
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        status = 500

        async def send_com_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        inicio = perf_counter()
        self.metrics.in_progress.inc()
        try:
            await self.app(scope, receive, send_com_status)
        finally:
            self.metrics.in_progress.dec()
            self.metrics.observe(
                scope["method"], route_label(scope), status, perf_counter() - inicio
            )
