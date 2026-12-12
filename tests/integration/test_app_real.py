"""A aplicação inteira, em processo, com as dependências reais.

Lifespan real, Redis real (db 15) e o calendário BVMF real — o único ponto da suíte em
que o caminho completo request → dependência → serviço → Redis/calendário roda sem
nenhum dublê e sem container. O E2E faz o mesmo contra a imagem; aqui a falha aponta
direto para a linha, e a cobertura conta.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest
import redis.asyncio as aioredis
from asgi_lifespan import LifespanManager
from prometheus_client.parser import text_string_to_metric_families
from pydantic import SecretStr

from b3datetime.config import Settings
from b3datetime.main import create_app
from tests.integration.conftest import REDIS_TEST_URL

pytestmark = [pytest.mark.integration, pytest.mark.slow]


@pytest.fixture
async def cliente_real(real_redis: aioredis.Redis) -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(_env_file=None, redis_url=REDIS_TEST_URL)
    await real_redis.set(settings.redis_key_open, "10:00")
    await real_redis.set(settings.redis_key_close, "17:00")
    app = create_app(settings)
    async with (
        LifespanManager(app, startup_timeout=180),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c,
    ):
        yield c


async def test_horarios_vem_do_redis_real(cliente_real: httpx.AsyncClient) -> None:
    r = await cliente_real.get("/v1/hours")
    assert r.status_code == 200, r.text
    assert r.json() == {"open": "10:00", "close": "17:00"}
    assert (await cliente_real.get("/v1/hours/open")).json() == {"time": "10:00"}


async def test_health_saudavel_com_tudo_real(cliente_real: httpx.AsyncClient) -> None:
    r = await cliente_real.get("/v1/health")
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["status"] == "healthy"
    assert corpo["redis_status"] == "connected"
    assert corpo["cache"]["redis_connected"] is True
    assert corpo["calendar"]["available"] is True


async def test_calendario_real_responde_pelos_endpoints(cliente_real: httpx.AsyncClient) -> None:
    info = (await cliente_real.get("/v1/calendar-info")).json()
    assert info["exchange"] == "BVMF"
    assert info["sessions_count"] > 2000  # ~10 anos de pregões

    hoje = (await cliente_real.get("/v1/is-trading-day")).json()
    assert date.fromisoformat(hoje["date"])
    assert isinstance(hoje["is_trading_day"], bool)


async def test_chave_apagada_no_redis_real_vira_404(
    cliente_real: httpx.AsyncClient, real_redis: aioredis.Redis
) -> None:
    await real_redis.delete(Settings(_env_file=None).redis_key_close)
    r = await cliente_real.get("/v1/hours/close")
    assert r.status_code == 404
    assert r.json()["detail"]["error"] == "Not Found"


async def test_bytes_invalidos_no_redis_real_viram_502(cliente_real: httpx.AsyncClient) -> None:
    """Com o Redis real e ``decode_responses=True``, é o redis-py que levanta ao decodificar.

    Regressão: o ``UnicodeDecodeError`` escapava e virava 500. O contrato promete 502 para
    qualquer valor fora de HH:MM.
    """
    bruto = aioredis.from_url(REDIS_TEST_URL)  # sem decode_responses: grava bytes crus
    try:
        await bruto.set(Settings(_env_file=None).redis_key_open, b"\xff\xfe")
    finally:
        await bruto.aclose()
    r = await cliente_real.get("/v1/hours")
    assert r.status_code == 502
    assert r.json()["detail"]["error"] == "Bad Gateway"


async def test_metricas_com_tudo_real(real_redis: aioredis.Redis) -> None:
    """``/metrics`` com o lifespan real: coletores do processo registrados no arranque, e o
    retrato das dependências vindo do Redis e do calendário de verdade."""
    token = "integracao-" + "x" * 32
    settings = Settings(_env_file=None, redis_url=REDIS_TEST_URL, metrics_token=SecretStr(token))
    await real_redis.set(settings.redis_key_open, "10:00")
    await real_redis.set(settings.redis_key_close, "17:00")
    app = create_app(settings)
    async with (
        LifespanManager(app, startup_timeout=180),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c,
    ):
        assert (await c.get("/v1/hours")).status_code == 200
        r = await c.get("/metrics", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200, r.text
    amostras = {s.name: s.value for f in text_string_to_metric_families(r.text) for s in f.samples}
    assert amostras["b3datetime_redis_up"] == 1.0
    assert amostras["b3datetime_calendar_up"] == 1.0
    assert amostras["b3datetime_calendar_sessions"] > 2000
    # ProcessCollector (lê /proc, só existe no Linux), PlatformCollector e GCCollector.
    assert "python_info" in amostras
    assert "python_gc_collections_total" in amostras
