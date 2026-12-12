"""``b3datetime.metrics``: token, rótulos, séries, exposição e middleware — sem I/O.

O formato exposto é contrato com o coletor externo: ``tests/contract/metricas.txt`` é o
snapshot de uma exposição de referência (nomes, tipos, ajudas, rótulos, baldes), e o
catálogo de ``docs/METRICAS.md`` precisa listar exatamente as séries ``b3datetime_*``.
Para regravar o snapshot depois de uma mudança deliberada:

    PYTHONPATH=src:. python tests/unit/test_metrics.py
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from prometheus_client.exposition import CONTENT_TYPE_PLAIN_0_0_4
from prometheus_client.parser import text_string_to_metric_families
from pydantic import SecretStr
from starlette.types import Message, Receive, Scope, Send

from b3datetime import metrics as modulo
from b3datetime.config import Settings
from b3datetime.main import _log_metrics_status
from b3datetime.metrics import (
    BEARER_CHALLENGE,
    LATENCY_BUCKETS,
    OTHER_METHOD,
    TOKEN_MIN_LENGTH,
    UNMATCHED_ROUTE,
    AppMetrics,
    CalendarState,
    DependencyState,
    MetricsMiddleware,
    effective_token,
    is_authorized,
    method_label,
    route_label,
    token_problem,
)
from b3datetime.routers.metrics import _calendar_state, _meia_noite
from tests.factories import make_calendar, make_empty_calendar

RAIZ = Path(__file__).resolve().parents[2]
SNAPSHOT = RAIZ / "tests" / "contract" / "metricas.txt"
CATALOGO = RAIZ / "docs" / "METRICAS.md"
TOKEN = "t0k3n-de-teste_com.todos~os+caracteres/validos=="


def estado_completo() -> DependencyState:
    return DependencyState(
        redis_up=True,
        cache_age={"open": 120.5, "close": None},
        cache_ttl_seconds=3600,
        connection_attempts={"success": 1, "failure": 2},
        read_errors=3,
        cache_fallbacks={"served": 4, "expired": 5, "missing": 6},
        calendar=CalendarState(
            sessions=2730, coverage_start=1473044400.0, coverage_end=1820554800.0
        ),
    )


def exposicao_de_referencia() -> str:
    metricas = AppMetrics(version="2.2.0", build="0123abc")
    metricas.observe("GET", "/v1/hours", 200, 0.012)
    metricas.observe("BREW", UNMATCHED_ROUTE, 404, 0.002)
    corpo, _ = metricas.export(estado_completo(), "")
    return corpo.decode("utf-8")


def _amostras(texto: str) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for familia in text_string_to_metric_families(texto)
        for s in familia.samples
    }


# --- Token ----------------------------------------------------------------------------


def test_tamanho_minimo_do_token() -> None:
    assert TOKEN_MIN_LENGTH == 32
    assert token_problem("a" * 31) == "tem menos de 32 caracteres"
    assert token_problem("a" * 32) is None


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("A" * 16 + "z" * 8 + "0123456789", id="alfanumerico"),
        pytest.param("-._~+/" + "a" * 26, id="pontuacao-do-b64token"),
        pytest.param("a" * 32 + "==", id="igual-no-fim"),
        pytest.param(TOKEN, id="misto"),
    ],
)
def test_token_valido(token: str) -> None:
    assert token_problem(token) is None
    assert effective_token(token) == token


@pytest.mark.parametrize(
    "token",
    [
        pytest.param("a" * 16 + "=" + "a" * 16, id="igual-no-meio"),
        pytest.param("a" * 16 + " " + "a" * 16, id="espaco"),
        pytest.param("a" * 32 + "\n", id="quebra-de-linha"),
        pytest.param("ã" * 32, id="nao-ascii"),
        pytest.param("a" * 31 + '"', id="aspas"),
    ],
)
def test_token_com_caractere_invalido(token: str) -> None:
    assert token_problem(token) == (
        "tem caractere fora do b64token da RFC 6750 (A-Z a-z 0-9 - . _ ~ + / e = no fim)"
    )
    assert effective_token(token) is None


@pytest.mark.parametrize("bruto", [None, "", "curto"])
def test_sem_token_utilizavel_o_endpoint_fica_desligado(bruto: str | None) -> None:
    assert effective_token(bruto) is None


@pytest.mark.parametrize(
    "header",
    [
        f"Bearer {TOKEN}",
        f"bearer {TOKEN}",
        f"BEARER {TOKEN}",
        f"Bearer   {TOKEN}",
        f"  Bearer {TOKEN}  ",
    ],
)
def test_autoriza_o_token_exato(header: str) -> None:
    assert is_authorized(header, TOKEN)


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        "Bearer",
        "Bearer ",
        f"Basic {TOKEN}",
        f"Bearer{TOKEN}",
        f"Token {TOKEN}",
        f"Bearer {TOKEN[:-1]}",
        f"Bearer {TOKEN}x",
        f"Bearer {TOKEN.upper()}",
        f"Bearer {TOKEN} {TOKEN}",
    ],
)
def test_recusa_o_resto(header: str | None) -> None:
    assert not is_authorized(header, TOKEN)


def test_desafio_bearer() -> None:
    assert BEARER_CHALLENGE == 'Bearer realm="metrics"'


# --- Rótulos --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "metodo", ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT"]
)
def test_metodo_conhecido_vira_ele_mesmo(metodo: str) -> None:
    assert method_label(metodo) == metodo


@pytest.mark.parametrize("metodo", ["BREW", "get", "PROPFIND", ""])
def test_metodo_inventado_vira_other(metodo: str) -> None:
    assert OTHER_METHOD == "OTHER"
    assert method_label(metodo) == OTHER_METHOD


class _Rota:
    def __init__(self, path: object) -> None:
        self.path = path


@pytest.mark.parametrize(
    ("scope", "esperado"),
    [
        pytest.param({"route": _Rota("/v1/hours")}, "/v1/hours", id="rota-de-api"),
        pytest.param(
            {"route": _Rota("/docs"), "root_path": "/p/static", "app_root_path": "/p"},
            "/docs",
            id="rota-tem-precedencia",
        ),
        pytest.param({"root_path": "/static", "app_root_path": ""}, "/static", id="mount"),
        pytest.param(
            {"root_path": "/b3datetime/static", "app_root_path": "/b3datetime"},
            "/static",
            id="mount-atras-do-proxy",
        ),
        pytest.param(
            {"route": _Rota(None), "root_path": "/s", "app_root_path": ""}, "/s", id="rota-sem-path"
        ),
        pytest.param({"root_path": "/b3datetime"}, UNMATCHED_ROUTE, id="nada-casou"),
        pytest.param({}, UNMATCHED_ROUTE, id="scope-vazio"),
        pytest.param(
            {"root_path": "/p", "app_root_path": "/p"}, UNMATCHED_ROUTE, id="sem-trecho-de-mount"
        ),
        pytest.param(
            {"root_path": "/x/static", "app_root_path": "/p"}, UNMATCHED_ROUTE, id="raiz-divergente"
        ),
        pytest.param(
            {"root_path": "/static", "app_root_path": None}, UNMATCHED_ROUTE, id="raiz-nao-str"
        ),
    ],
)
def test_rotulo_de_rota(scope: dict[str, Any], esperado: str) -> None:
    assert UNMATCHED_ROUTE == "<unmatched>"
    assert route_label(scope) == esperado


# --- Exposição ------------------------------------------------------------------------


def test_snapshot_do_formato_exposto() -> None:
    """Mudou nome, tipo, ajuda, rótulo ou balde? É mudança de contrato com o coletor:
    regrave o snapshot (ver o docstring do módulo) e atualize docs/METRICAS.md."""
    assert exposicao_de_referencia() == SNAPSHOT.read_text(encoding="utf-8")


def test_sem_series_created() -> None:
    """``disable_created_metrics``: sem a série gêmea ``*_created`` de cada contador."""
    assert "_created" not in exposicao_de_referencia()


def test_baldes_de_latencia() -> None:
    assert LATENCY_BUCKETS == (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def test_catalogo_da_documentacao_bate_com_o_exposto() -> None:
    """docs/METRICAS.md lista exatamente as famílias ``b3datetime_*`` expostas."""
    familias = text_string_to_metric_families(exposicao_de_referencia())
    # O parser tira o `_total` do nome dos contadores; a documentação usa o nome exposto.
    nomes = {f.name + "_total" if f.type == "counter" else f.name for f in familias}
    assert len(nomes) == 14
    catalogo = CATALOGO.read_text(encoding="utf-8")
    documentadas = set(re.findall(r"^\| `(b3datetime_[a-z_]+)` \|", catalogo, re.MULTILINE))
    assert documentadas == nomes


def test_sem_accept_o_formato_e_o_texto_classico() -> None:
    _, tipo = AppMetrics(version="v", build="b").export(estado_completo(), "")
    assert tipo == CONTENT_TYPE_PLAIN_0_0_4 == "text/plain; version=0.0.4; charset=utf-8"


def test_unidades_declaradas_no_openmetrics() -> None:
    """O texto clássico não tem ``# UNIT``; o OpenMetrics declara a unidade das séries em
    segundos, e o coletor a usa (o OTel Collector a leva para o OTLP)."""
    corpo, _ = AppMetrics(version="v", build="b").export(
        estado_completo(), "application/openmetrics-text"
    )
    unidades = [linha for linha in corpo.decode().splitlines() if linha.startswith("# UNIT")]
    assert unidades == [
        "# UNIT b3datetime_cache_age_seconds seconds",
        "# UNIT b3datetime_cache_ttl_seconds seconds",
        "# UNIT b3datetime_calendar_coverage_start_timestamp_seconds seconds",
        "# UNIT b3datetime_calendar_coverage_end_timestamp_seconds seconds",
    ]


def test_accept_openmetrics() -> None:
    corpo, tipo = AppMetrics(version="v", build="b").export(
        estado_completo(), "application/openmetrics-text; version=1.0.0"
    )
    assert tipo.startswith("application/openmetrics-text; version=1.0.0; charset=utf-8")
    assert corpo.decode().endswith("# EOF\n")


def test_estado_sem_calendario_e_sem_cache() -> None:
    estado = DependencyState(
        redis_up=False,
        cache_age={"open": None, "close": None},
        cache_ttl_seconds=60,
        connection_attempts={"success": 0, "failure": 7},
        read_errors=0,
        cache_fallbacks={"served": 0, "expired": 0, "missing": 1},
    )
    corpo, _ = AppMetrics(version="v", build="b").export(estado, "")
    amostras = _amostras(corpo.decode())
    assert amostras[("b3datetime_redis_up", ())] == 0.0
    assert amostras[("b3datetime_calendar_up", ())] == 0.0
    assert amostras[("b3datetime_cache_ttl_seconds", ())] == 60.0
    assert amostras[("b3datetime_redis_connection_attempts_total", (("result", "failure"),))] == 7.0
    nomes = {nome for nome, _ in amostras}
    assert not any(
        n.startswith("b3datetime_calendar_") and n != "b3datetime_calendar_up" for n in nomes
    )
    assert "b3datetime_cache_age_seconds" not in nomes


def test_calendario_sem_janela() -> None:
    """Um calendário vazio não tem cobertura: só a contagem de sessões aparece."""
    estado = DependencyState(
        redis_up=True,
        cache_age={},
        cache_ttl_seconds=1,
        connection_attempts={},
        read_errors=0,
        cache_fallbacks={},
        calendar=CalendarState(sessions=0, coverage_start=None, coverage_end=1.0),
    )
    corpo, _ = AppMetrics(version="v", build="b").export(estado, "")
    amostras = _amostras(corpo.decode())
    assert amostras[("b3datetime_calendar_sessions", ())] == 0.0
    assert amostras[("b3datetime_calendar_coverage_end_timestamp_seconds", ())] == 1.0
    assert ("b3datetime_calendar_coverage_start_timestamp_seconds", ()) not in amostras


def test_cada_app_tem_o_seu_registry() -> None:
    a, b = AppMetrics(version="v", build="b"), AppMetrics(version="v", build="b")
    a.observe("GET", "/x", 200, 0.1)
    assert a.registry is not b.registry
    corpo, _ = b.export(estado_completo(), "")
    assert 'route="/x"' not in corpo.decode()


def test_coletores_do_processo_sao_registrados_uma_vez() -> None:
    metricas = AppMetrics(version="v", build="b")
    corpo, _ = metricas.export(estado_completo(), "")
    assert "python_info" not in corpo.decode()

    metricas.register_runtime_collectors()
    metricas.register_runtime_collectors()  # idempotente: não duplica séries
    texto = metricas.export(estado_completo(), "")[0].decode()
    assert texto.count("# TYPE python_info gauge") == 1
    assert "python_gc_collections_total" in texto


def test_coletor_do_processo_vai_para_o_registry_da_app(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fora do Linux o ``ProcessCollector`` não emite nada, então a exposição não prova
    onde ele foi registrado: o dublê prova (no Linux da imagem, o E2E confere as séries)."""
    registros: list[object] = []

    def espiao(*, registry: object) -> None:
        registros.append(registry)

    monkeypatch.setattr(modulo, "ProcessCollector", espiao)
    metricas = AppMetrics(version="v", build="b")
    metricas.register_runtime_collectors()
    assert registros == [metricas.registry]


TOQUIO = ZoneInfo("Asia/Tokyo")


def test_meia_noite_no_fuso_pedido() -> None:
    """Um fuso que não é o da máquina (nem UTC, nem São Paulo): com ``tzinfo`` perdido, o
    datetime ingênuo seria lido no fuso local e o valor mudaria de máquina para máquina."""
    assert _meia_noite(date(2024, 1, 1), TOQUIO) == 1704034800.0  # 2023-12-31T15:00Z
    assert _meia_noite(None, TOQUIO) is None


def test_estado_do_calendario() -> None:
    assert _calendar_state(make_calendar(), TOQUIO) == CalendarState(
        sessions=len(make_calendar()), coverage_start=1704034800.0, coverage_end=1735570800.0
    )
    assert _calendar_state(make_empty_calendar(), TOQUIO) == CalendarState(0, None, None)


def test_observe_normaliza_o_metodo_e_usa_o_status_como_texto() -> None:
    metricas = AppMetrics(version="v", build="b")
    metricas.observe("PROPFIND", "/r", 418, 0.3)
    amostras = _amostras(metricas.export(estado_completo(), "")[0].decode())
    rotulos = (("method", "OTHER"), ("route", "/r"), ("status", "418"))
    assert amostras[("b3datetime_http_requests_total", rotulos)] == 1.0
    duracao = (("method", "OTHER"), ("route", "/r"))
    assert amostras[("b3datetime_http_request_duration_seconds_sum", duracao)] == 0.3


# --- Middleware -----------------------------------------------------------------------


async def _receive() -> Message:
    return {"type": "http.request"}


def _relogio(monkeypatch: pytest.MonkeyPatch, *instantes: float) -> None:
    valores: Iterator[float] = iter(instantes)
    monkeypatch.setattr("b3datetime.metrics.perf_counter", lambda: next(valores))


async def _passar(metricas: AppMetrics, app: Any, scope: dict[str, Any]) -> list[Message]:
    enviados: list[Message] = []

    async def send(message: Message) -> None:
        enviados.append(message)

    await MetricsMiddleware(app, metrics=metricas)(scope, _receive, send)
    return enviados


def _amostras_de(metricas: AppMetrics) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    return _amostras(metricas.export(estado_completo(), "")[0].decode())


async def test_middleware_conta_status_rota_e_duracao(monkeypatch: pytest.MonkeyPatch) -> None:
    metricas = AppMetrics(version="v", build="b")
    durante: list[float] = []

    async def app(scope: Scope, _receive: Receive, send: Send) -> None:
        durante.append(_amostras_de(metricas)[("b3datetime_http_requests_in_progress", ())])
        scope["route"] = _Rota("/v1/hours")
        await send({"type": "http.response.start", "status": 201, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    _relogio(monkeypatch, 10.0, 10.25)
    enviados = await _passar(metricas, app, {"type": "http", "method": "GET", "path": "/v1/hours"})

    assert [m["type"] for m in enviados] == ["http.response.start", "http.response.body"]
    assert durante == [1.0]
    amostras = _amostras_de(metricas)
    assert amostras[("b3datetime_http_requests_in_progress", ())] == 0.0
    rotulos = (("method", "GET"), ("route", "/v1/hours"), ("status", "201"))
    assert amostras[("b3datetime_http_requests_total", rotulos)] == 1.0
    duracao = (("method", "GET"), ("route", "/v1/hours"))
    assert amostras[("b3datetime_http_request_duration_seconds_sum", duracao)] == 0.25


async def test_excecao_antes_da_resposta_conta_500(monkeypatch: pytest.MonkeyPatch) -> None:
    metricas = AppMetrics(version="v", build="b")

    async def app(_scope: Scope, _receive: Receive, _send: Send) -> None:
        raise RuntimeError("bug")

    _relogio(monkeypatch, 1.0, 1.5)
    with pytest.raises(RuntimeError, match="bug"):
        await _passar(metricas, app, {"type": "http", "method": "GET", "path": "/x"})

    amostras = _amostras_de(metricas)
    rotulos = (("method", "GET"), ("route", UNMATCHED_ROUTE), ("status", "500"))
    assert amostras[("b3datetime_http_requests_total", rotulos)] == 1.0
    assert amostras[("b3datetime_http_requests_in_progress", ())] == 0.0


async def test_excecao_depois_de_responder_conta_o_status_enviado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    metricas = AppMetrics(version="v", build="b")

    async def app(_scope: Scope, _receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("no meio do corpo")

    _relogio(monkeypatch, 1.0, 2.0)
    with pytest.raises(RuntimeError):
        await _passar(metricas, app, {"type": "http", "method": "GET", "path": "/x"})
    rotulos = (("method", "GET"), ("route", UNMATCHED_ROUTE), ("status", "200"))
    assert _amostras_de(metricas)[("b3datetime_http_requests_total", rotulos)] == 1.0


@pytest.mark.parametrize("tipo", ["lifespan", "websocket"])
async def test_scope_que_nao_e_http_passa_sem_contar(tipo: str) -> None:
    metricas = AppMetrics(version="v", build="b")
    vistos: list[str] = []

    async def app(scope: Scope, _receive: Receive, _send: Send) -> None:
        vistos.append(scope["type"])

    await _passar(metricas, app, {"type": tipo})
    assert vistos == [tipo]
    texto = metricas.export(estado_completo(), "")[0].decode()
    assert "b3datetime_http_requests_total{" not in texto


# --- Arranque -------------------------------------------------------------------------

DESLIGADO = "Métricas: /metrics desligado (METRICS_TOKEN não definido)"


@pytest.mark.parametrize(
    ("token", "nivel", "mensagem"),
    [
        pytest.param(None, logging.INFO, DESLIGADO, id="ausente"),
        pytest.param("", logging.INFO, DESLIGADO, id="vazio"),
        pytest.param(
            "curto",
            logging.ERROR,
            "Métricas: /metrics desligado — METRICS_TOKEN inválido: tem menos de 32 caracteres",
            id="invalido",
        ),
        pytest.param(
            TOKEN, logging.INFO, "Métricas: /metrics ligado (exige Authorization: Bearer)", id="ok"
        ),
    ],
)
def test_log_do_arranque_diz_se_o_endpoint_esta_ligado(
    caplog: pytest.LogCaptureFixture, token: str | None, nivel: int, mensagem: str
) -> None:
    """Uma linha só, e nunca o valor do token — nem o inválido."""
    cfg = Settings(_env_file=None, metrics_token=SecretStr(token) if token is not None else None)
    with caplog.at_level(logging.INFO, logger="b3datetime.main"):
        _log_metrics_status(cfg)
    assert [(r.levelno, r.getMessage()) for r in caplog.records] == [(nivel, mensagem)]
    if token:
        assert token not in caplog.text


def test_token_nao_aparece_no_repr_das_settings() -> None:
    assert TOKEN not in repr(Settings(_env_file=None, metrics_token=SecretStr(TOKEN)))


if __name__ == "__main__":
    SNAPSHOT.write_text(exposicao_de_referencia(), encoding="utf-8")
    print(f"snapshot gravado em {SNAPSHOT.relative_to(RAIZ)}")  # noqa: T201
