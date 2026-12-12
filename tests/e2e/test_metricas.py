"""``GET /metrics`` na imagem: autenticação, formato e métricas do processo de verdade.

``/metrics`` fica fora do OpenAPI (é endpoint de operação), então não entra na cobertura
de 100% do contrato de ``test_contrato.py``; estes testes são a cobertura dele. Contra
produção (``E2E_BASE_URL``) só vale a garantia negativa: sem o token, nunca 200.
"""

from __future__ import annotations

import os

import pytest
from prometheus_client.parser import text_string_to_metric_families

from tests.e2e.conftest import Ambiente, Execucao

pytestmark = pytest.mark.e2e

Amostras = dict[str, dict[tuple[tuple[str, str], ...], float]]


def _amostras(texto: str) -> Amostras:
    saida: Amostras = {}
    for familia in text_string_to_metric_families(texto):
        for s in familia.samples:
            saida.setdefault(s.name, {})[tuple(sorted(s.labels.items()))] = s.value
    return saida


def _token(amb: Ambiente) -> str:
    if amb.metricas_token is None:
        pytest.skip("o METRICS_TOKEN deste ambiente não é conhecido (produção)")
    return amb.metricas_token


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="sem-header"),
        pytest.param({"Authorization": "Bearer " + "0" * 64}, id="token-inventado"),
        pytest.param({"Authorization": "Basic YWRtaW46YWRtaW4="}, id="basic"),
        pytest.param({"Authorization": "Bearer"}, id="sem-credencial"),
    ],
)
def test_sem_o_token_nunca_200(principal: Ambiente, headers: dict[str, str]) -> None:
    """Vale também para produção: 401 com o endpoint ligado, 404 com ele desligado."""
    r = principal.http.get("/metrics", headers=headers)
    assert r.status_code in (401, 404), r.text
    assert "b3datetime_" not in r.text
    if r.status_code == 401:
        assert r.headers["www-authenticate"] == 'Bearer realm="metrics"'
        assert r.headers["cache-control"] == "no-store"


def test_401_no_ambiente_com_token(principal: Ambiente) -> None:
    _token(principal)
    r = principal.http.get("/metrics")
    assert r.status_code == 401
    assert r.json() == {
        "detail": {"error": "Unauthorized", "message": "Token de métricas ausente ou inválido"}
    }


def test_coleta_com_o_token(principal: Ambiente) -> None:
    token = _token(principal)
    assert principal.http.get("/v1/hours").status_code == 200

    r = principal.http.get("/metrics", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "text/plain; version=0.0.4; charset=utf-8"
    assert r.headers["cache-control"] == "no-store"
    amostras = _amostras(r.text)

    raiz = principal.http.get("/").json()
    (rotulos,) = amostras["b3datetime_build_info"]
    assert dict(rotulos) == {"version": raiz["version"], "build": raiz["build"]}
    esperado = os.environ.get("E2E_BUILD")
    if esperado:
        assert raiz["build"] == esperado

    assert amostras["b3datetime_redis_up"][()] == 1.0
    assert amostras["b3datetime_calendar_up"][()] == 1.0
    assert amostras["b3datetime_calendar_sessions"][()] > 2000
    horas = (("method", "GET"), ("route", "/v1/hours"), ("status", "200"))
    assert amostras["b3datetime_http_requests_total"][horas] >= 1.0
    # O ProcessCollector só tem o que ler no Linux: é a imagem, não o host, que responde.
    assert amostras["process_resident_memory_bytes"][()] > 0
    assert amostras["process_open_fds"][()] > 0
    assert "python_info" in amostras
    assert not any(nome.endswith("_created") for nome in amostras)


def test_openmetrics_negociado(principal: Ambiente) -> None:
    token = _token(principal)
    r = principal.http.get(
        "/metrics",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/openmetrics-text; version=1.0.0",
        },
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/openmetrics-text; version=1.0.0")
    assert r.text.endswith("# EOF\n")


def test_sem_metrics_token_o_endpoint_nao_existe(execucao: Execucao) -> None:
    """O padrão da imagem: sem METRICS_TOKEN, 404 igual ao de uma rota inexistente."""
    amb = execucao.ambiente("sem_redis")
    inexistente = amb.http.get("/nao-existe")
    r = amb.http.get("/metrics", headers={"Authorization": "Bearer " + "0" * 64})
    assert r.status_code == inexistente.status_code == 404
    assert r.json() == inexistente.json()


def test_log_do_arranque_sem_o_token(execucao: Execucao) -> None:
    """O arranque diz se /metrics está ligado — e nunca escreve o token."""
    orquestrador = execucao.orquestrador
    principal = execucao.ambiente("principal")
    desligado = execucao.ambiente("sem_redis")
    assert orquestrador is not None
    assert principal.container is not None
    assert desligado.container is not None
    token = _token(principal)

    log_principal = orquestrador.logs(principal.container, "all")
    assert "Métricas: /metrics ligado (exige Authorization: Bearer)" in log_principal
    assert token not in log_principal
    assert "Métricas: /metrics desligado (METRICS_TOKEN não definido)" in orquestrador.logs(
        desligado.container, "all"
    )
