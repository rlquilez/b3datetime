"""Contadores de eventos do ``RedisService`` (``RedisStats``), lidos por ``GET /metrics``.

Contagens exatas: cada evento conta uma vez, no lugar certo, e o que o throttle barra não
é tentativa de conexão.
"""

from __future__ import annotations

import fakeredis
import fakeredis.aioredis
import pytest

from b3datetime.config import Settings
from b3datetime.services.redis_service import RedisService, RedisStats, RedisUnavailableError
from tests.conftest import FakeClock


def _servico(settings: Settings, server: fakeredis.FakeServer, clock: FakeClock) -> RedisService:
    return RedisService(
        settings,
        client_factory=lambda: fakeredis.aioredis.FakeRedis(server=server, decode_responses=True),
        now_fn=clock,
    )


async def test_comeca_zerado(redis_service: RedisService) -> None:
    assert redis_service.stats == RedisStats(0, 0, 0, 0, 0, 0)


async def test_conexao_bem_sucedida_conta_uma_vez(redis_service: RedisService) -> None:
    await redis_service.get_trading_hours()
    await redis_service.get_trading_hours()
    assert redis_service.stats == RedisStats(connections_succeeded=1)


async def test_cada_conexao_nova_conta(
    redis_service: RedisService, clock: FakeClock, settings: Settings
) -> None:
    await redis_service.connect()
    await redis_service.aclose()
    clock.advance(settings.redis_reconnect_interval_seconds + 1)
    await redis_service.connect()
    assert redis_service.stats == RedisStats(connections_succeeded=2)


async def test_falha_de_conexao_conta_e_o_throttle_nao(
    settings: Settings, fake_server: fakeredis.FakeServer, clock: FakeClock
) -> None:
    fake_server.connected = False
    service = _servico(settings, fake_server, clock)

    await service.connect()
    await service.connect()  # barrada pelo throttle: não é tentativa
    assert service.stats.connections_failed == 1

    clock.advance(settings.redis_reconnect_interval_seconds + 1)
    await service.connect()
    assert service.stats == RedisStats(connections_failed=2)

    fake_server.connected = True
    clock.advance(settings.redis_reconnect_interval_seconds + 1)
    await service.connect()
    assert service.stats == RedisStats(connections_succeeded=1, connections_failed=2)


async def test_erro_de_leitura_e_cache_servido(
    redis_service: RedisService, fake_server: fakeredis.FakeServer, clock: FakeClock
) -> None:
    await redis_service.get_trading_hours()
    fake_server.connected = False
    clock.advance(60)

    assert await redis_service.get_trading_hours() == ("10:00", "18:00")
    # Um MGET que falhou; as duas chaves servidas do cache.
    assert redis_service.stats == RedisStats(
        connections_succeeded=1, read_errors=1, fallbacks_served=2
    )
    # O cliente é preservado: a próxima leitura tenta de novo, e cada falha conta.
    await redis_service.get_trading_hours()
    assert redis_service.stats == RedisStats(
        connections_succeeded=1, read_errors=2, fallbacks_served=4
    )


async def test_cache_expirado(
    redis_service: RedisService,
    fake_server: fakeredis.FakeServer,
    clock: FakeClock,
    settings: Settings,
) -> None:
    await redis_service.get_trading_hours()
    fake_server.connected = False
    clock.advance(settings.cache_ttl_seconds + 1)

    with pytest.raises(RedisUnavailableError):
        await redis_service.get_trading_hours()
    # A primeira chave já levanta: a segunda nem é avaliada.
    assert redis_service.stats == RedisStats(
        connections_succeeded=1, read_errors=1, fallbacks_expired=1
    )
    with pytest.raises(RedisUnavailableError):
        await redis_service.get_trading_hours()
    assert redis_service.stats == RedisStats(
        connections_succeeded=1, read_errors=2, fallbacks_expired=2
    )


async def test_sem_cache(
    settings: Settings, fake_server: fakeredis.FakeServer, clock: FakeClock
) -> None:
    fake_server.connected = False
    service = _servico(settings, fake_server, clock)

    with pytest.raises(RedisUnavailableError):
        await service.get_open_time()
    # Sem cliente não há MGET, logo nenhum erro de leitura: só a conexão que falhou.
    assert service.stats == RedisStats(connections_failed=1, fallbacks_missing=1)
    # A segunda leitura nem tenta conectar (throttle), mas é outro fallback sem cache.
    with pytest.raises(RedisUnavailableError):
        await service.get_open_time()
    assert service.stats == RedisStats(connections_failed=1, fallbacks_missing=2)
