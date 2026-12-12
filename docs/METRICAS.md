# Métricas da B3 DateTime API (`GET /metrics`)

A API expõe as próprias métricas em `GET /metrics`, no formato de exposição do
Prometheus, para serem coletadas por qualquer solução compatível (Prometheus, Grafana
Alloy, OpenTelemetry Collector, VictoriaMetrics, Datadog etc.). O endpoint vem
**desligado**. Para ligá-lo, defina um token na variável de ambiente `METRICS_TOKEN` do
container. Toda coleta precisa mandar esse token no header
`Authorization: Bearer <token>`.

## Sumário

- [Em 1 minuto](#em-1-minuto)
- [Configuração](#configuração)
- [Autenticação e respostas](#autenticação-e-respostas)
- [Endereço da coleta](#endereço-da-coleta)
- [Configurando o coletor](#configurando-o-coletor)
- [Catálogo de métricas](#catálogo-de-métricas)
- [Consultas PromQL úteis](#consultas-promql-úteis)
- [Alertas sugeridos](#alertas-sugeridos)
- [Segurança](#segurança)
- [Como é implementado](#como-é-implementado)

## Em 1 minuto

```bash
# 1. Gere um token (64 caracteres hexadecimais) e guarde-o no cofre de segredos.
openssl rand -hex 32

# 2. Passe-o ao container.
docker run -d -p 8000:8000 \
  -e REDIS_URL_ENV=redis://redis-host:6379 \
  -e METRICS_TOKEN="<o token gerado>" \
  b3datetime:latest

# 3. Colete.
curl -s -H "Authorization: Bearer <o token gerado>" http://localhost:8000/metrics
```

No arranque, o log diz em que estado o endpoint ficou. O valor do token nunca é logado.

```text
b3datetime.main - INFO - Métricas: /metrics ligado (exige Authorization: Bearer)
```

## Configuração

| Variável | Descrição | Padrão |
|---|---|---|
| `METRICS_TOKEN` | Token exigido em `GET /metrics`. Vazio ou ausente: endpoint desligado | vazio |

Como as demais variáveis, `METRICS_TOKEN` é lida do ambiente (ou de um `.env` local), e o
nome não diferencia maiúsculas de minúsculas.

**Regras do token**, conferidas no arranque:

- **pelo menos 32 caracteres**;
- só caracteres do `b64token` da [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750#section-2.1):
  `A-Z a-z 0-9 - . _ ~ + /`, com `=` permitido apenas no fim. Espaços, aspas e caracteres
  não-ASCII ficam de fora.

`openssl rand -hex 32` e `python -c "import secrets; print(secrets.token_urlsafe(48))"`
geram tokens válidos.

**Estados**, anunciados por uma linha de log no arranque:

| `METRICS_TOKEN` | `GET /metrics` | Log do arranque |
|---|---|---|
| ausente ou vazio (padrão) | `404`, idêntico ao de uma rota inexistente | `INFO … /metrics desligado (METRICS_TOKEN não definido)` |
| inválido (curto ou com caractere fora do alfabeto) | `404`: o endpoint fica desligado, a API sobe normalmente | `ERROR … METRICS_TOKEN inválido: <motivo>` |
| válido | `401` sem o token certo, `200` com ele | `INFO … /metrics ligado (exige Authorization: Bearer)` |

Um token inválido **não derruba a aplicação**: a API de negócio continua no ar, só as
métricas ficam desligadas, e o `ERROR` no log diz por quê. Derrubar o processo por causa
de uma variável de observabilidade tiraria do ar o que ela deveria observar.

**Exemplos de configuração do container:**

```yaml
# Docker Compose: o valor vem de um .env fora do repositório
services:
  b3datetime:
    image: <registry>/b3datetime:latest
    environment:
      REDIS_URL_ENV: redis://redis:6379
      ROOT_PATH: /b3datetime
      METRICS_TOKEN: ${B3DATETIME_METRICS_TOKEN:?defina B3DATETIME_METRICS_TOKEN}
```

```yaml
# Kubernetes: o token num Secret, nunca no manifesto do Deployment
apiVersion: v1
kind: Secret
metadata:
  name: b3datetime-metrics
type: Opaque
stringData:
  token: "<saída de openssl rand -hex 32>"
---
# trecho do container no Deployment
env:
  - name: METRICS_TOKEN
    valueFrom:
      secretKeyRef:
        name: b3datetime-metrics
        key: token
```

**Rotação.** Há um token só. Para trocar, atualize o segredo do coletor e o do container,
e reinicie o container. Entre os dois passos, a coleta recebe `401` (o `up` do job vai a
`0`) por no máximo um intervalo de coleta.

## Autenticação e respostas

```mermaid
---
config:
  theme: base
  look: neo
  layout: dagre
  fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
  htmlLabels: false
  themeCSS: ".edgeLabel rect { opacity: 1 !important; } .edge-thickness-normal { stroke-width: 1.5px !important; }"
  themeVariables:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
    fontSize: 15px
    primaryColor: "#FFFFFF"
    primaryTextColor: "#334155"
    primaryBorderColor: "#DCE4EC"
    nodeBorder: "#DCE4EC"
    lineColor: "#8895A9"
    textColor: "#475569"
    edgeLabelBackground: "#FFFFFF"
    clusterBkg: "#F8FCFA"
    clusterBorder: "#C8E5DA"
    titleColor: "#257361"
  flowchart:
    curve: basis
    nodeSpacing: 28
    rankSpacing: 50
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    col("`**Coletor**
    GET /metrics`")
    tok{"METRICS_TOKEN válido?"}
    hdr{"Bearer com o token?"}
    nf("`**404 Not Found**
    igual a uma rota inexistente`")
    un("`**401 Unauthorized**
    WWW-Authenticate: Bearer`")
    ok("`**200 OK**
    métricas no formato Prometheus`")

    col --> tok
    tok -->|não| nf
    tok -->|sim| hdr
    hdr -->|não| un
    hdr -->|sim| ok
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef falha fill:#FDF3F4,stroke:#EBC4CB,stroke-width:1.5px,color:#9B3B4D
    classDef gate fill:#FFFFFF,stroke:#334155,stroke-width:2px,color:#334155
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    class col entrada
    class tok,hdr gate
    class nf externo
    class un falha
    class ok principal
```

| Situação | Status | Headers | Corpo |
|---|---|---|---|
| Endpoint desligado (sem token válido configurado) | `404` | — | `{"detail": "Not Found"}` |
| Sem `Authorization`, outro esquema (`Basic`…) ou token errado | `401` | `WWW-Authenticate: Bearer realm="metrics"`, `Cache-Control: no-store` | `{"detail": {"error": "Unauthorized", "message": "Token de métricas ausente ou inválido"}}` |
| `Authorization: Bearer <token>` correto | `200` | `Content-Type` do formato negociado, `Cache-Control: no-store` | a exposição |

- O esquema `Bearer` aceita qualquer caixa (`bearer`, `BEARER`). O token é comparado em
  tempo constante (`secrets.compare_digest`), byte a byte e com caixa exata.
- O token **só** vai no header. Não existe parâmetro de query: ele ficaria gravado nos logs
  de acesso do gateway e do uvicorn.
- **Formato negociado pelo `Accept`.** O padrão é o texto clássico
  (`text/plain; version=0.0.4; charset=utf-8`). Com
  `Accept: application/openmetrics-text`, a resposta sai em OpenMetrics 1.0.0
  (`application/openmetrics-text; version=1.0.0; charset=utf-8`). O Prometheus negocia
  sozinho e a série é a mesma nos dois formatos.
- `/metrics` **não aparece no OpenAPI** nem no Swagger/ReDoc. É endpoint de operação, não
  faz parte do contrato público da API.

## Endereço da coleta

| Por onde | URL | Quando usar |
|---|---|---|
| Direto no container (rede interna) | `http://<host-do-container>:8000/metrics` | **Recomendado.** Não passa pela borda e o endpoint pode ser bloqueado no gateway (ver [Segurança](#segurança)) |
| Pelo gateway, em produção | `https://api.quilez.cloud/b3datetime/metrics` | Coletor fora da rede do container. Funciona com o Kong em `strip_path: true` ou `false` |

Com `ROOT_PATH=/b3datetime`, o container aceita tanto `/metrics` (Kong com
`strip_path: true`) quanto `/b3datetime/metrics` (`strip_path: false`), como os demais
endpoints.

**Intervalo de coleta:** de 15 a 60 s. Cada coleta lê contadores em memória e faz **um
`PING` no Redis** (com o timeout de `REDIS_SOCKET_TIMEOUT_SECONDS`) para medir
`b3datetime_redis_up`. Como no `/v1/health`, esse ping também dispara a reconexão ao Redis
quando ele volta, respeitando `REDIS_RECONNECT_INTERVAL_SECONDS`.

## Configurando o coletor

Em todos os exemplos, o token fica num arquivo ou numa variável de ambiente do coletor,
nunca no arquivo de configuração versionado.

### Prometheus

```yaml
scrape_configs:
  - job_name: b3datetime
    scrape_interval: 30s
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/secrets/b3datetime-metrics-token
    static_configs:
      - targets: ["b3datetime:8000"]
```

Pelo gateway, troque o destino:

```yaml
    scheme: https
    metrics_path: /b3datetime/metrics
    static_configs:
      - targets: ["api.quilez.cloud"]
```

### Grafana Alloy

```alloy
prometheus.scrape "b3datetime" {
  // Sem job_name, o Alloy usa "prometheus.scrape.b3datetime" e os alertas abaixo não casam.
  job_name        = "b3datetime"
  targets         = [{"__address__" = "b3datetime:8000"}]
  metrics_path    = "/metrics"
  scrape_interval = "30s"

  authorization {
    type             = "Bearer"
    credentials_file = "/var/run/secrets/b3datetime-metrics-token"
  }

  forward_to = [prometheus.remote_write.default.receiver]
}
```

### OpenTelemetry Collector

O receiver `prometheus` (distribuição *contrib* ou *k8s*) usa a mesma sintaxe de
`scrape_configs` do Prometheus:

```yaml
receivers:
  prometheus:
    config:
      scrape_configs:
        - job_name: b3datetime
          scrape_interval: 30s
          metrics_path: /metrics
          authorization:
            type: Bearer
            credentials_file: /etc/otelcol/b3datetime-metrics-token
          static_configs:
            - targets: ["b3datetime:8000"]

exporters:
  otlp:
    endpoint: <backend-de-métricas>:4317

service:
  pipelines:
    metrics:
      receivers: [prometheus]
      exporters: [otlp]
```

### VictoriaMetrics (`vmagent`)

O `vmagent` aceita o mesmo bloco `scrape_configs` do Prometheus. Use o exemplo acima com
`-promscrape.config=<arquivo>`.

### Verificação manual

```bash
TOKEN=$(cat /caminho/do/token)

# 200 e a exposição
curl -s -H "Authorization: Bearer $TOKEN" http://b3datetime:8000/metrics | head

# 401: o endpoint está ligado e protegido
curl -s -o /dev/null -w '%{http_code}\n' http://b3datetime:8000/metrics
```

## Catálogo de métricas

Todas as séries da aplicação têm o prefixo `b3datetime_`. Os contadores começam em zero
a cada arranque do processo: use `rate()`/`increase()`, nunca o valor bruto. A tabela
abaixo é verificada pela suíte (`tests/unit/test_metrics.py`): uma série nova sem linha
aqui, ou uma linha sem série, reprova o CI.

### Aplicação

| Métrica | Tipo | Rótulos | Descrição |
|---|---|---|---|
| `b3datetime_build_info` | gauge (sempre `1`) | `version`, `build` | Versão SemVer e commit em execução, os mesmos de `GET /`. Use para correlacionar mudanças de comportamento com deploys |
| `b3datetime_http_requests_total` | counter | `method`, `route`, `status` | Requisições HTTP atendidas |
| `b3datetime_http_request_duration_seconds` | histogram | `method`, `route` | Tempo de atendimento dentro da aplicação, da chegada da requisição ao fim do corpo da resposta. Não inclui rede nem gateway |
| `b3datetime_http_requests_in_progress` | gauge | — | Requisições em atendimento no instante da coleta. A própria coleta conta, então o mínimo é `1` |

**Rótulos HTTP**, todos com cardinalidade limitada:

- `route`: o **template** da rota, nunca o caminho cru (`/v1/trading-days`, não
  `/v1/trading-days?start=…`). Valores possíveis: `/`, `/v1/hours`, `/v1/hours/open`,
  `/v1/hours/close`, `/v1/is-trading-day`, `/v1/trading-days`, `/v1/calendar-info`,
  `/v1/health`, `/docs`, `/redoc`, `/openapi.json`, `/metrics` e `/static` (todos os
  assets da documentação). Um caminho que não casa com nenhuma rota vira `<unmatched>`,
  então varreduras e scanners não criam séries novas;
- `method`: `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE`, `OPTIONS`, `TRACE`,
  `CONNECT`, ou `OTHER` para qualquer método inventado;
- `status`: o código HTTP enviado. Uma exceção não tratada antes da resposta conta como
  `500`.

**Baldes do histograma**, em segundos: `0.005`, `0.01`, `0.025`, `0.05`, `0.1`, `0.25`,
`0.5`, `1`, `2.5`, `5`, `10` e `+Inf`. O teste de carga do CI mede o pior caso
(`/v1/trading-days` no span máximo) entre 3 e 8 ms, e o limiar de p95 dele é 250 ms.

### Redis e cache local

| Métrica | Tipo | Rótulos | Descrição |
|---|---|---|---|
| `b3datetime_redis_up` | gauge | — | `1` se o `PING` ao Redis respondeu nesta coleta, `0` se não |
| `b3datetime_redis_connection_attempts_total` | counter | `result` = `success` \| `failure` | Tentativas de (re)conexão ao Redis desde o arranque. As barradas pelo `REDIS_RECONNECT_INTERVAL_SECONDS` não contam |
| `b3datetime_redis_read_errors_total` | counter | — | Leituras (`MGET`) dos horários que falharam com erro do Redis ou de rede |
| `b3datetime_cache_fallbacks_total` | counter | `result` = `served` \| `expired` \| `missing` | Leituras de um campo (abertura ou fechamento) resolvidas pelo cache local com o Redis fora: `served` = servido do cache (resposta `200`); `expired` = cache mais velho que o TTL (`503`); `missing` = nunca houve cache (`503`) |
| `b3datetime_cache_age_seconds` | gauge | `field` = `open` \| `close` | Idade do valor em cache de cada horário. **Sem série** enquanto o campo nunca foi lido com sucesso |
| `b3datetime_cache_ttl_seconds` | gauge | — | Validade do cache local (`CACHE_TTL_SECONDS`), para comparar com a idade |

### Calendário de negociação

| Métrica | Tipo | Rótulos | Descrição |
|---|---|---|---|
| `b3datetime_calendar_up` | gauge | — | `1` se o calendário foi construído no arranque, `0` se não (os endpoints de datas respondem `503`) |
| `b3datetime_calendar_sessions` | gauge | — | Sessões de negociação carregadas (~2.700 para a janela padrão de 10 anos) |
| `b3datetime_calendar_coverage_start_timestamp_seconds` | gauge | — | Início da janela coberta, como Unix timestamp da meia-noite do dia no `TIMEZONE` |
| `b3datetime_calendar_coverage_end_timestamp_seconds` | gauge | — | Fim da janela coberta (a última sessão conhecida pelo `exchange_calendars`, cerca de um ano à frente) |

Sem calendário, só `b3datetime_calendar_up` (valendo `0`) aparece. A janela é calculada no
arranque e se move a cada reinício.

### Processo e runtime (biblioteca `prometheus_client`)

Séries padrão, com os mesmos nomes de qualquer aplicação Python instrumentada, o que
permite reaproveitar painéis prontos:

| Métrica | Tipo | Descrição |
|---|---|---|
| `process_cpu_seconds_total` | counter | CPU (usuário + sistema) consumida pelo processo |
| `process_resident_memory_bytes` | gauge | Memória residente (RSS) |
| `process_virtual_memory_bytes` | gauge | Memória virtual |
| `process_open_fds` / `process_max_fds` | gauge | Descritores de arquivo abertos e o limite |
| `process_start_time_seconds` | gauge | Instante do arranque (Unix timestamp). Muda a cada reinício |
| `python_info` | gauge | Versão do Python (`version`, `implementation`, `major`, `minor`, `patchlevel`) |
| `python_gc_objects_collected_total` | counter | Objetos coletados pelo GC, por `generation` |
| `python_gc_objects_uncollectable_total` | counter | Objetos que o GC não conseguiu liberar, por `generation` |
| `python_gc_collections_total` | counter | Execuções do GC, por `generation` |

As séries `process_*` leem `/proc` e existem só no Linux, ou seja, na imagem. Rodando
localmente no macOS, elas não aparecem. As séries `*_created` da biblioteca estão
desligadas, porque dobrariam a cardinalidade sem servir a nenhum painel.

### Exemplo de coleta

Trecho de uma coleta da imagem com o Redis fora do ar (o valor de `build` é ilustrativo):

```text
# HELP b3datetime_build_info Versão (SemVer) e commit (SHA) em execução.
# TYPE b3datetime_build_info gauge
b3datetime_build_info{build="3f2a9c1",version="2.2.0"} 1.0
# HELP b3datetime_http_requests_total Requisições HTTP atendidas, por método, template de rota e status.
# TYPE b3datetime_http_requests_total counter
b3datetime_http_requests_total{method="GET",route="/v1/health",status="503"} 1.0
b3datetime_http_requests_total{method="GET",route="/v1/hours",status="503"} 1.0
# HELP b3datetime_redis_up 1 se o ping ao Redis respondeu nesta coleta, 0 se não.
# TYPE b3datetime_redis_up gauge
b3datetime_redis_up 0.0
# HELP b3datetime_redis_connection_attempts_total Tentativas de (re)conexão ao Redis desde o arranque, por resultado.
# TYPE b3datetime_redis_connection_attempts_total counter
b3datetime_redis_connection_attempts_total{result="failure"} 1.0
b3datetime_redis_connection_attempts_total{result="success"} 0.0
# HELP b3datetime_cache_fallbacks_total Leituras resolvidas pelo cache local com o Redis fora, por resultado.
# TYPE b3datetime_cache_fallbacks_total counter
b3datetime_cache_fallbacks_total{result="expired"} 0.0
b3datetime_cache_fallbacks_total{result="missing"} 1.0
b3datetime_cache_fallbacks_total{result="served"} 0.0
# HELP b3datetime_calendar_up 1 se o calendário de negociação foi construído, 0 se não.
# TYPE b3datetime_calendar_up gauge
b3datetime_calendar_up 1.0
# HELP b3datetime_calendar_sessions Sessões de negociação carregadas no calendário.
# TYPE b3datetime_calendar_sessions gauge
b3datetime_calendar_sessions 2731.0
```

A exposição completa de referência, com todas as ajudas e todos os baldes, está em
[`tests/contract/metricas.txt`](../tests/contract/metricas.txt). É o snapshot que a
suíte compara: qualquer mudança de nome, tipo, ajuda, rótulo ou balde aparece no diff.

## Consultas PromQL úteis

```promql
# Taxa de requisições por rota
sum by (route) (rate(b3datetime_http_requests_total[5m]))

# Fração de erros 5xx
sum(rate(b3datetime_http_requests_total{status=~"5.."}[5m]))
  / sum(rate(b3datetime_http_requests_total[5m]))

# Latência p95 por rota
histogram_quantile(0.95,
  sum by (le, route) (rate(b3datetime_http_request_duration_seconds_bucket[5m])))

# 503 por dependência fora: horários (Redis) vs. datas (calendário)
sum by (route) (rate(b3datetime_http_requests_total{status="503"}[5m]))

# 502: o Redis devolveu um valor fora do contrato HH:MM
sum(rate(b3datetime_http_requests_total{status="502"}[5m]))

# Quanto do TTL o cache já consumiu (perto de 1 = os horários vão virar 503)
max(b3datetime_cache_age_seconds) / scalar(b3datetime_cache_ttl_seconds)

# Dias de cobertura restantes no calendário
(b3datetime_calendar_coverage_end_timestamp_seconds - time()) / 86400

# Versão em produção, e quando mudou
b3datetime_build_info
changes(process_start_time_seconds[1d])
```

## Alertas sugeridos

```yaml
groups:
  - name: b3datetime
    rules:
      - alert: B3DateTimeColetaFalhando
        # Inclui 401: token do coletor diferente do METRICS_TOKEN do container.
        expr: up{job="b3datetime"} == 0
        for: 5m
      - alert: B3DateTimeRedisFora
        expr: b3datetime_redis_up == 0
        for: 5m
      - alert: B3DateTimeServindoCache
        # O Redis caiu e os horários saem do cache local: ainda 200, mas com prazo.
        expr: increase(b3datetime_cache_fallbacks_total{result="served"}[10m]) > 0
      - alert: B3DateTimeHorariosIndisponiveis
        # Cache expirado ou inexistente: os clientes já recebem 503.
        expr: increase(b3datetime_cache_fallbacks_total{result=~"expired|missing"}[5m]) > 0
      - alert: B3DateTimeCalendarioFora
        expr: b3datetime_calendar_up == 0
        for: 5m
      - alert: B3DateTimeCoberturaDoCalendarioAcabando
        # O fim da janela só anda quando o processo reinicia.
        expr: (b3datetime_calendar_coverage_end_timestamp_seconds - time()) < 30 * 86400
      - alert: B3DateTimeErros5xx
        expr: |
          sum(rate(b3datetime_http_requests_total{status=~"5.."}[5m]))
            / sum(rate(b3datetime_http_requests_total[5m])) > 0.05
        for: 10m
      - alert: B3DateTimeLatenciaAlta
        expr: |
          histogram_quantile(0.95,
            sum by (le) (rate(b3datetime_http_request_duration_seconds_bucket{route!="/metrics"}[5m]))) > 0.25
        for: 10m
```

## Segurança

- **O token é a única barreira, se a coleta passar pelo gateway.** Com `METRICS_TOKEN`
  definido, `https://api.quilez.cloud/b3datetime/metrics` responde `401` a quem não o tem,
  mas responde. Prefira coletar direto no container, pela rede interna, e bloquear o
  caminho na borda. Por exemplo: uma regra no Cloudflare que bloqueie
  `/b3datetime/metrics`, ou uma rota no Kong para esse caminho com o plugin
  `request-termination` (ou `ip-restriction` liberando só o coletor).
- **Coleta pelo Cloudflare:** a proteção contra bots pode responder ao coletor com um
  desafio (header `cf-mitigated`, status `403`) em vez de repassar a requisição. Se a
  coleta precisar passar pela borda, crie uma regra de *skip* do WAF para o IP do coletor
  nesse caminho.
- **O conteúdo não tem segredo nem dado pessoal:** contagens, tempos, versão, estado das
  dependências. Ainda assim revela a superfície e o uso da API, e por isso fica protegido.
- **O token nunca é logado**, nem quando é inválido (o log diz só o motivo), e fica fora
  do `repr` das settings (`SecretStr`).
- **Sem cache intermediário:** as respostas `200` e `401` levam `Cache-Control: no-store`.
- **Força bruta:** com 32 caracteres no mínimo (64 hex com `openssl rand -hex 32`, 256
  bits), adivinhar não é viável. Mesmo assim, um volume anormal de `401` aparece em
  `b3datetime_http_requests_total{route="/metrics",status="401"}`.
- **CORS:** a API libera leitura a qualquer origem, sem credenciais. Uma página de outro
  site só lê `/metrics` se já tiver o token: um header `Authorization` não é cookie, e o
  navegador nunca o envia sozinho.

## Como é implementado

- `src/b3datetime/metrics.py`: um `CollectorRegistry` **por aplicação** (nunca o global da
  biblioteca), os contadores HTTP, o `MetricsMiddleware` (ASGI puro) e as regras do token.
  É o único módulo que importa `prometheus_client`, o que o contrato
  `prometheus-so-nas-metricas` do import-linter garante.
- `src/b3datetime/routers/metrics.py`: a rota, a dependência de autenticação e o retrato
  do estado de Redis, cache e calendário, montado a cada coleta.
- `src/b3datetime/services/redis_service.py` (`RedisStats`): os contadores de conexão,
  erro de leitura e fallback, incrementados onde cada evento acontece.
- Os coletores do processo leem `/proc` e por isso são registrados no `lifespan`, não em
  `create_app()`: o import da aplicação não faz I/O.
- O middleware fica **dentro** do CORS e **fora** do `RootPathPrefixMiddleware`. Mede a
  aplicação toda, inclusive os assets e os `404`, e lê o template da rota depois do
  atendimento (o `APIRoute` o grava no scope; o `Mount` de `/static`, o prefixo do mount).
- Testes: `tests/unit/test_metrics.py` (token, rótulos, snapshot do formato, catálogo
  deste documento, middleware), `tests/unit/test_redis_stats.py`,
  `tests/property/test_token_metricas.py`, `tests/api/test_metrics.py` (a app inteira nas
  três formas de proxy), `tests/integration/test_app_real.py` (lifespan real),
  `tests/e2e/test_metricas.py` (a imagem) e o smoke da imagem.
