"""``GET /metrics`` na app inteira, em processo: autenticação, formato e o que é medido."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import fakeredis
import fakeredis.aioredis
import httpx
import pytest
from fastapi import FastAPI
from prometheus_client.parser import text_string_to_metric_families
from pydantic import SecretStr

from b3datetime.config import Settings
from b3datetime.services.calendar_service import TradingCalendar
from b3datetime.services.redis_service import RedisService
from tests.conftest import PREFIX, FakeClock, ProxyMode, SpyRedis, as_redis, build_app

# Gerado a cada execução, como no E2E: um literal com cara de credencial no repositório é
# o que o gitleaks existe para barrar, e nenhum teste depende do valor.
TOKEN = secrets.token_hex(32)
AUTH = frozendict({"Authorization": f"Bearer {TOKEN}"})
Amostras = dict[tuple[str, tuple[tuple[str, str], ...]], float]


@pytest.fixture
def settings() -> Settings:
    """Settings da suíte com o token ligado (sobrepõe a fixture do conftest neste módulo)."""
    return Settings(_env_file=None, metrics_token=SecretStr(TOKEN))


def _amostras(texto: str) -> Amostras:
    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for familia in text_string_to_metric_families(texto)
        for s in familia.samples
    }


async def _coletar(client: httpx.AsyncClient, caminho: str = "/metrics") -> Amostras:
    r = await client.get(caminho, headers=AUTH)
    assert r.status_code == 200, r.text
    return _amostras(r.text)


@asynccontextmanager
async def _cliente(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


# --- Autenticação ---------------------------------------------------------------------


@pytest.mark.parametrize("token", [None, "", "curto-demais"])
async def test_sem_token_valido_o_endpoint_responde_como_rota_inexistente(
    redis_service: RedisService, test_calendar: TradingCalendar, token: str | None
) -> None:
    """Desligado (padrão) ou com token inválido: 404 idêntico ao de uma rota que não
    existe — nem com o "token" no header ele aparece."""
    cfg = Settings(_env_file=None, metrics_token=SecretStr(token) if token is not None else None)
    app = build_app(cfg, redis_service, test_calendar)
    async with _cliente(app) as c:
        inexistente = await c.get("/nao-existe")
        for headers in ({}, {"Authorization": f"Bearer {token}"}):
            r = await c.get("/metrics", headers=headers)
            assert r.status_code == 404
            assert r.json() == inexistente.json() == {"detail": "Not Found"}
            assert "www-authenticate" not in r.headers


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="sem-header"),
        pytest.param({"Authorization": f"Basic {TOKEN}"}, id="outro-esquema"),
        pytest.param({"Authorization": f"Bearer {TOKEN[:-1]}"}, id="token-errado"),
        pytest.param({"Authorization": "Bearer"}, id="sem-credencial"),
    ],
)
async def test_401_sem_o_token_certo(client: httpx.AsyncClient, headers: dict[str, str]) -> None:
    r = await client.get("/metrics", headers=headers)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == 'Bearer realm="metrics"'
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {
        "detail": {"error": "Unauthorized", "message": "Token de métricas ausente ou inválido"}
    }


async def test_401_nao_toca_o_redis(
    settings: Settings,
    seeded_redis: fakeredis.aioredis.FakeRedis,
    clock: FakeClock,
    test_calendar: TradingCalendar,
) -> None:
    """A autenticação é dependência da rota e roda antes de tudo: sem token, nenhum ping."""
    spy = SpyRedis(seeded_redis)
    service = RedisService(settings, client_factory=lambda: as_redis(spy), now_fn=clock)
    app = build_app(settings, service, test_calendar)
    async with _cliente(app) as c:
        assert (await c.get("/metrics")).status_code == 401
        assert spy.calls["ping"] == 0
        assert (await c.get("/metrics", headers=AUTH)).status_code == 200
        # Uma conexão (ping) e o ping do retrato.
        assert spy.calls["ping"] == 2


# --- Formato --------------------------------------------------------------------------


async def test_200_no_formato_de_texto_do_prometheus(client: httpx.AsyncClient) -> None:
    r = await client.get("/metrics", headers=AUTH)
    assert r.status_code == 200
    assert r.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    assert r.headers["cache-control"] == "no-store"
    amostras = _amostras(r.text)
    versao = Settings(_env_file=None).api_version
    assert amostras[("b3datetime_build_info", (("build", "local"), ("version", versao)))] == 1.0


async def test_openmetrics_pelo_accept(client: httpx.AsyncClient) -> None:
    r = await client.get(
        "/metrics",
        headers={**AUTH, "Accept": "application/openmetrics-text;version=1.0.0,text/plain;q=0.5"},
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/openmetrics-text; version=1.0.0")
    assert r.text.endswith("# EOF\n")


async def test_fora_do_schema_openapi(client: httpx.AsyncClient) -> None:
    """Endpoint de operação, não de negócio: fora do contrato público (ver o router)."""
    assert "/metrics" not in (await client.get("/openapi.json")).json()["paths"]


# --- O que é medido -------------------------------------------------------------------


async def test_requisicoes_sao_contadas_por_template_de_rota(client: httpx.AsyncClient) -> None:
    await client.get("/v1/hours")
    await client.get("/v1/hours")
    await client.get("/static/favicon.png")
    await client.get("/nao-existe")
    await client.request("BREW", "/v1/hours")
    await client.get("/metrics")  # 401: tentativa sem token também aparece

    amostras = await _coletar(client)

    def contagem(metodo: str, rota: str, status: str) -> float:
        rotulos = (("method", metodo), ("route", rota), ("status", status))
        return amostras.get(("b3datetime_http_requests_total", rotulos), 0.0)

    assert contagem("GET", "/v1/hours", "200") == 2.0
    assert contagem("GET", "/static", "200") == 1.0
    assert contagem("GET", "<unmatched>", "404") == 1.0
    assert contagem("OTHER", "/v1/hours", "405") == 1.0
    assert contagem("GET", "/metrics", "401") == 1.0
    duracao = (("method", "GET"), ("route", "/v1/hours"))
    assert amostras[("b3datetime_http_request_duration_seconds_count", duracao)] == 2.0
    # A própria coleta está em andamento enquanto o corpo é montado.
    assert amostras[("b3datetime_http_requests_in_progress", ())] == 1.0


async def test_estado_das_dependencias(
    client: httpx.AsyncClient, test_calendar: TradingCalendar
) -> None:
    await client.get("/v1/hours")
    amostras = await _coletar(client)

    assert amostras[("b3datetime_redis_up", ())] == 1.0
    assert amostras[("b3datetime_redis_connection_attempts_total", (("result", "success"),))] == 1.0
    assert amostras[("b3datetime_redis_connection_attempts_total", (("result", "failure"),))] == 0.0
    assert amostras[("b3datetime_redis_read_errors_total", ())] == 0.0
    for resultado in ("served", "expired", "missing"):
        assert amostras[("b3datetime_cache_fallbacks_total", (("result", resultado),))] == 0.0
    # O relógio do serviço é o FakeClock, parado: o cache acabou de ser escrito.
    assert amostras[("b3datetime_cache_age_seconds", (("field", "open"),))] == 0.0
    assert amostras[("b3datetime_cache_age_seconds", (("field", "close"),))] == 0.0
    assert amostras[("b3datetime_cache_ttl_seconds", ())] == 3600.0
    assert amostras[("b3datetime_calendar_up", ())] == 1.0
    assert amostras[("b3datetime_calendar_sessions", ())] == len(test_calendar)
    # 2024-01-01 e 2024-12-31 à meia-noite de São Paulo (UTC-3).
    assert amostras[("b3datetime_calendar_coverage_start_timestamp_seconds", ())] == 1704078000.0
    assert amostras[("b3datetime_calendar_coverage_end_timestamp_seconds", ())] == 1735614000.0


async def test_janela_do_calendario_no_fuso_das_settings(
    redis_service: RedisService, test_calendar: TradingCalendar
) -> None:
    """O fuso vem das settings, não da máquina: Tóquio não é o fuso de nenhum ambiente
    de teste, então um ``tzinfo`` perdido mudaria o valor em qualquer lugar."""
    cfg = Settings(_env_file=None, metrics_token=SecretStr(TOKEN), timezone="Asia/Tokyo")
    async with _cliente(build_app(cfg, redis_service, test_calendar)) as c:
        amostras = await _coletar(c)
    assert amostras[("b3datetime_calendar_coverage_start_timestamp_seconds", ())] == 1704034800.0
    assert amostras[("b3datetime_calendar_coverage_end_timestamp_seconds", ())] == 1735570800.0


async def test_cache_nunca_lido_nao_tem_serie(client: httpx.AsyncClient) -> None:
    nomes = {nome for nome, _ in await _coletar(client)}
    assert "b3datetime_cache_age_seconds" not in nomes


async def test_redis_fora_e_fallback_do_cache(
    client: httpx.AsyncClient, fake_server: fakeredis.FakeServer, clock: FakeClock
) -> None:
    await client.get("/v1/hours")
    fake_server.connected = False
    clock.advance(90)
    assert (await client.get("/v1/hours")).status_code == 200  # servido do cache

    amostras = await _coletar(client)
    assert amostras[("b3datetime_redis_up", ())] == 0.0
    assert amostras[("b3datetime_redis_read_errors_total", ())] == 1.0
    assert amostras[("b3datetime_cache_fallbacks_total", (("result", "served"),))] == 2.0
    assert amostras[("b3datetime_cache_age_seconds", (("field", "open"),))] == 90.0


async def test_sem_calendario(settings: Settings, redis_service: RedisService) -> None:
    app = build_app(settings, redis_service, None)
    async with _cliente(app) as c:
        amostras = await _coletar(c)
    assert amostras[("b3datetime_calendar_up", ())] == 0.0
    assert ("b3datetime_calendar_sessions", ()) not in amostras


async def test_atras_do_proxy(proxied_client: httpx.AsyncClient, proxy_mode: ProxyMode) -> None:
    """Nas três formas de proxy, ``/metrics`` responde e conta a rota pelo template."""
    publico = f"{proxy_mode.root_path}/metrics" if proxy_mode.root_path else "/metrics"
    assert (await proxied_client.get(proxy_mode.upstream(publico))).status_code == 401
    amostras = await _coletar(proxied_client, proxy_mode.upstream(publico))
    rotulos = (("method", "GET"), ("route", "/metrics"), ("status", "401"))
    assert amostras[("b3datetime_http_requests_total", rotulos)] == 1.0
    assert proxy_mode.root_path in ("", PREFIX)
