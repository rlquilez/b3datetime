"""``GET /metrics``: métricas no formato do Prometheus, só com o token Bearer.

Fora do schema OpenAPI de propósito (``include_in_schema=False``). É endpoint de operação,
para um coletor, não de negócio: entrar no contrato público obrigaria o E2E de contrato, o
k6 e o DAST passivo da produção a alcançar 2xx, o que exigiria o token como secret no CI.
A documentação dele é ``docs/METRICAS.md``.

| Situação | Resposta |
|---|---|
| ``METRICS_TOKEN`` ausente, vazio ou inválido | 404 ``{"detail":"Not Found"}``, igual a uma rota inexistente |
| Sem ``Authorization: Bearer``, ou token errado | 401, ``WWW-Authenticate: Bearer realm="metrics"`` |
| Token certo | 200, formato de texto do Prometheus (ou OpenMetrics, pelo ``Accept``) |

A autenticação é uma dependência da rota, então roda **antes** das outras: sem token, nada
toca o Redis.
"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from b3datetime.config import Settings
from b3datetime.dependencies import RedisDep, SettingsDep
from b3datetime.metrics import (
    BEARER_CHALLENGE,
    AppMetrics,
    CalendarState,
    DependencyState,
    effective_token,
    is_authorized,
)
from b3datetime.services.calendar_service import TradingCalendar
from b3datetime.services.redis_service import RedisService

router = APIRouter(include_in_schema=False)

# Nenhuma resposta do endpoint pode ficar em cache intermediário: o 200 é um retrato do
# instante, e o 401 não pode ser servido a quem depois apresentar o token.
NO_STORE = frozendict({"Cache-Control": "no-store"})
UNAUTHORIZED_DETAIL = frozendict(
    {
        "error": "Unauthorized",
        "message": "Token de métricas ausente ou inválido",
    }
)
UNAUTHORIZED_HEADERS = frozendict({"WWW-Authenticate": BEARER_CHALLENGE, **NO_STORE})
# O `Headers` do Starlette ignora a caixa do nome; a constante evita um literal na função.
AUTHORIZATION = "authorization"


def require_metrics_token(request: Request, settings: SettingsDep) -> None:
    """404 com o endpoint desligado; 401 sem o token certo. Mesma resposta para ausente e
    errado: não revela se o token existe nem quão perto se chegou dele."""
    raw = settings.metrics_token.get_secret_value() if settings.metrics_token else None
    expected = effective_token(raw)
    if expected is None:
        # Sem `detail`, o Starlette usa a frase do status: o mesmo corpo do 404 de rota
        # inexistente. Desligado, o endpoint nem parece existir.
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
    if not is_authorized(request.headers.get(AUTHORIZATION), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=UNAUTHORIZED_DETAIL,
            headers=UNAUTHORIZED_HEADERS,
        )


@router.get("/metrics", dependencies=[Depends(require_metrics_token)])
async def metrics(request: Request, redis: RedisDep, settings: SettingsDep) -> Response:
    """Métricas da aplicação, do processo e das dependências."""
    calendar: TradingCalendar | None = getattr(request.app.state, "calendar", None)
    app_metrics: AppMetrics = request.app.state.metrics
    state = await _dependency_state(redis, calendar, settings)
    body, content_type = app_metrics.export(state, request.headers.get("accept", ""))
    return Response(content=body, media_type=content_type, headers=NO_STORE)


# A lógica mora fora do handler: o mutmut não muta funções decoradas (`@router.get`).


def _meia_noite(dia: date | None, tz: ZoneInfo) -> float | None:
    """Meia-noite do dia no fuso das settings, em segundos desde a época."""
    return datetime.combine(dia, time.min, tzinfo=tz).timestamp() if dia is not None else None


def _calendar_state(calendar: TradingCalendar | None, tz: ZoneInfo) -> CalendarState | None:
    if calendar is None:
        return None
    start, end = calendar.coverage
    return CalendarState(
        sessions=len(calendar),
        coverage_start=_meia_noite(start, tz),
        coverage_end=_meia_noite(end, tz),
    )


async def _dependency_state(
    redis: RedisService, calendar: TradingCalendar | None, settings: Settings
) -> DependencyState:
    """O retrato das dependências: o mesmo ping do health, mais os contadores do serviço."""
    stats = redis.stats
    cache = redis.local_cache
    return DependencyState(
        redis_up=await redis.is_connected(),
        cache_age={
            "open": cache.get_age_seconds(settings.redis_key_open),
            "close": cache.get_age_seconds(settings.redis_key_close),
        },
        cache_ttl_seconds=settings.cache_ttl_seconds,
        connection_attempts={
            "success": stats.connections_succeeded,
            "failure": stats.connections_failed,
        },
        read_errors=stats.read_errors,
        cache_fallbacks={
            "served": stats.fallbacks_served,
            "expired": stats.fallbacks_expired,
            "missing": stats.fallbacks_missing,
        },
        calendar=_calendar_state(calendar, settings.tz),
    )
