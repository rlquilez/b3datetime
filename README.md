<div align="center">
  <img src=".github/logo.svg" alt="B3 DateTime API" width="400">

  <h1>B3 DateTime API</h1>

  <p>API REST em Python para consultar horários de operação e dias de negociação da B3 (Bolsa de Valores de São Paulo)</p>

  <p><strong>Versão atual: 2.2.1</strong></p>

  <p>
    <a href="https://api.quilez.cloud/b3datetime/v1/hours"><b>🌐 API em produção</b></a> ·
    <a href="https://api.quilez.cloud/b3datetime/docs"><b>📘 Swagger UI</b></a> ·
    <a href="https://api.quilez.cloud/b3datetime/redoc"><b>📗 ReDoc</b></a> ·
    <a href="https://api.quilez.cloud/b3datetime/openapi.json"><b>🧾 OpenAPI</b></a>
  </p>

  <p>
    <a href="https://github.com/rlquilez/b3datetime/actions/workflows/ci.yml"><img src="https://github.com/rlquilez/b3datetime/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
    <a href="https://github.com/rlquilez/b3datetime/releases"><img src="https://img.shields.io/github/v/release/rlquilez/b3datetime?sort=semver&label=vers%C3%A3o" alt="Versão"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/rlquilez/b3datetime" alt="Licença MIT"></a>
    <img src="https://img.shields.io/badge/python-3.15-3776AB?logo=python&logoColor=white" alt="Python 3.15">
    <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI">
    <img src="https://img.shields.io/badge/docker-amd64%20%7C%20arm64-2496ED?logo=docker&logoColor=white" alt="Docker multi-arch">
    <a href="https://www.conventionalcommits.org/pt-br/"><img src="https://img.shields.io/badge/Conventional%20Commits-1.0.0-FE5196?logo=conventionalcommits&logoColor=white" alt="Conventional Commits"></a>
  </p>
</div>

## 📑 Sumário

- [Visão geral](#-visão-geral)
- [Comece em 30 segundos](#-comece-em-30-segundos)
- [Arquitetura](#️-arquitetura)
- [Endpoints](#-endpoints)
- [Cliente Python completo](#-cliente-python-completo)
- [Autenticação](#-autenticação)
- [Documentação interativa](#-documentação-interativa)
- [Proxy reverso (Kong)](#-proxy-reverso-kong)
- [Configuração](#️-configuração)
- [Cache e fallback](#-cache-e-fallback)
- [Métricas (`/metrics`)](#-métricas-metrics)
- [Docker](#-docker)
- [Desenvolvimento local](#-desenvolvimento-local)
- [Testes](#-testes)
- [Qualidade e CI/CD](#-qualidade-e-cicd)
- [Versionamento e Release](#️-versionamento-e-release)
- [Segurança](#️-segurança)
- [Limitações e considerações](#-limitações-e-considerações)
- [Migração da v1 para a v2](#-migração-da-v1-para-a-v2)
- [Contribuindo](#-contribuindo)
- [Licença](#-licença)

## 📋 Visão geral

A B3 DateTime API responde, por REST e sem autenticação, às perguntas mais comuns de quem automatiza rotinas ligadas ao pregão da B3:

- **A que horas a bolsa abre e fecha hoje?** — `GET /v1/hours` (lido do Redis, com cache local de 1 h)
- **Hoje tem pregão?** — `GET /v1/is-trading-day`
- **Quais são os dias de pregão (ou os feriados e fins de semana) de um período?** — `GET /v1/trading-days`
- **Que datas o calendário consegue responder?** — `GET /v1/calendar-info`
- **A API e suas dependências estão saudáveis?** — `GET /v1/health`

O calendário é o **BVMF** do [`exchange_calendars`](https://github.com/gerrymanoim/exchange_calendars), construído em processo; os horários vêm do **Redis**, gravados por um processo externo a este repositório. A API roda como imagem Docker atrás do **Kong Gateway**.

| | |
|---|---|
| **Base de produção** | `https://api.quilez.cloud/b3datetime/v1/` |
| **Documentação interativa** | [Swagger UI](https://api.quilez.cloud/b3datetime/docs) · [ReDoc](https://api.quilez.cloud/b3datetime/redoc) · [openapi.json](https://api.quilez.cloud/b3datetime/openapi.json) |
| **Autenticação** | Nenhuma no momento — veja [Autenticação](#-autenticação) |
| **Timezone** | `America/Sao_Paulo` em todas as datas e horas |

## 🚀 Comece em 30 segundos

Sem chave, sem cadastro: basta chamar.

```bash
curl https://api.quilez.cloud/b3datetime/v1/hours
# {"open":"10:00","close":"17:00"}

curl https://api.quilez.cloud/b3datetime/v1/is-trading-day
# {"date":"2026-09-04","is_trading_day":true}
```

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

hours = requests.get(f"{BASE_URL}/hours", timeout=10).json()
print(f"Pregão das {hours['open']} às {hours['close']}")

today = requests.get(f"{BASE_URL}/is-trading-day", timeout=10).json()
print("Hoje tem pregão" if today["is_trading_day"] else "Hoje não tem pregão")
```

## 🏗️ Arquitetura

### Visão de contexto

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
    nodeSpacing: 50
    rankSpacing: 60
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    cliente("`**Cliente**
    curl · Python · navegador`")
    kong("`**Kong Gateway**
    rota /b3datetime`")
    subgraph container["Container b3datetime"]
        api("`**FastAPI / Uvicorn**
        --proxy-headers`")
        cache[("`**Cache local**
        TTL 1 h`")]
        bvmf("`**Exchange Calendars**
        calendário BVMF`")
    end
    escritor("`**Escritor de horários**
    fora deste repositório`")
    redis[("`**Redis**
    b3:trading:hours:*`")]

    cliente -- "HTTPS" --> kong
    kong -- "ROOT_PATH=/b3datetime" --> api
    api <--> cache
    api --> bvmf
    api -- "MGET" --> redis
    escritor -- "SET" --> redis
    classDef dados fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class cliente entrada
    class kong gateway
    class api principal
    class cache,bvmf servico
    class redis dados
    class escritor externo
    style container fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
```

**Características**

- **FastAPI** com documentação Swagger UI e ReDoc servida **localmente** (assets versionados, sem CDN)
- **Redis assíncrono** (`redis.asyncio`), leitura atômica das duas chaves via `MGET` e reconexão automática
- **Cache local** com fallback de até 1 hora quando o Redis está indisponível
- **Exchange Calendars**: calendário oficial BVMF, com janela de cobertura móvel e consultável
- **Proxy-aware**: funciona atrás de um prefixo de gateway nos dois modos do Kong (`strip_path` `true` e `false`)
- **Docker multi-arch** (linux/amd64, linux/arm64), usuário sem privilégios, sem `pip` na imagem
- **CI/CD** com testes por bloco em Python 3.15, análise estática, varreduras de segurança, smoke test, E2E, DAST e carga na imagem real, diagramas verificados como o GitHub os desenha e quality gate bloqueante do SonarQube

### Mapa de módulos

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
    nodeSpacing: 26
    rankSpacing: 45
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    entry("`**Entrada do pacote**
    python -m b3datetime`")
    main("`**main.py**
    create_app · lifespan · handlers`")
    mw("`**middleware.py**
    RootPathPrefixMiddleware`")
    met("`**metrics.py**
    AppMetrics · MetricsMiddleware`")
    docs("`**documentacao.py**
    Swagger UI · ReDoc`")
    static("`**static/**
    assets servidos em /static`")
    subgraph routers["routers"]
        direction LR
        root("`**root.py**
        GET /`")
        hours("`**hours.py**
        /v1/hours`")
        dates("`**dates.py**
        /v1/trading-days …`")
        health("`**health.py**
        /v1/health`")
        mtr("`**metrics.py**
        GET /metrics`")
        ex("`**openapi_examples.py**
        exemplos compartilhados`")
    end
    dep("`**dependencies.py**
    RedisDep · CalendarDep`")
    subgraph services["services"]
        direction LR
        redis("`**redis_service.py**
        RedisService · RedisCache`")
        cal("`**calendar_service.py**
        TradingCalendar`")
    end
    cfg("`**config.py**
    Settings · relógio · redact_url`")

    entry --> main
    main --> mw & met & docs & routers
    mw ~~~ met ~~~ docs --> static
    routers --> dep --> services --> cfg
    routers --> met
    main --> services
    classDef dados fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class entry,dep entrada
    class main principal
    class mw,docs gateway
    class static,ex externo
    class root,hours,dates,health,mtr,redis,cal servico
    class cfg,met dados
    style routers fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
    style services fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
```

**Nada faz I/O em tempo de import.** Os serviços são construídos no `lifespan` e ficam em `app.state`; os routers os recebem via `Depends`. Uma falha na construção do calendário não derruba o processo: a API sobe, os endpoints de data respondem `503` e `/v1/health` torna o estado visível.

### Leitura dos horários (`/v1/hours`)

```mermaid
---
config:
  theme: base
  look: neo
  fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
  themeCSS: ".messageText, .loopText, .loopText tspan, .sectionTitle, .sectionTitle tspan { paint-order: stroke; stroke: #F8FAFC; stroke-width: 12px; stroke-linejoin: round; }"
  themeVariables:
    fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
    fontSize: 15px
    actorBkg: "#FFFFFF"
    actorBorder: "#B9CBDF"
    actorTextColor: "#334155"
    actorLineColor: "#8895A9"
    signalColor: "#8895A9"
    signalTextColor: "#334155"
    labelBoxBkgColor: "#F8FAFD"
    labelBoxBorderColor: "#B9CBDF"
    labelTextColor: "#344C68"
    loopTextColor: "#344C68"
    noteBkgColor: "#FFFAF4"
    noteBorderColor: "#E6CEB1"
    noteTextColor: "#8B623C"
    activationBkgColor: "#E8F7F2"
    activationBorderColor: "#0F9F87"
  sequence:
    mirrorActors: false
    width: 90
    actorMargin: 30
    boxMargin: 12
    messageMargin: 42
    noteMargin: 12
    diagramMarginX: 24
---
sequenceDiagram
    participant C as Cliente
    participant K as Kong
    participant A as API
    participant L as Cache
    participant R as Redis
    rect rgb(248, 250, 252)
    C->>K: GET /b3datetime/v1/hours
    K->>A: GET /v1/hours
    A->>R: MGET open, close
    alt Redis respondeu
        R-->>A: open, close
        A->>L: grava com horário
        alt alguma chave ausente
            A-->>C: 404 Not Found
        else valor fora de HH:MM
            A-->>C: 502 Bad Gateway
        else
            A-->>C: 200 open, close
        end
    else Redis indisponível
        A->>L: idade do cache?
        alt cache dentro do TTL
            A-->>C: 200 do cache
        else cache vazio ou expirado
            A-->>C: 503 Service Unavailable
        end
    end
    end
```

### Estados do health check

```mermaid
---
config:
  theme: base
  look: neo
  layout: dagre
  fontFamily: "Inter, -apple-system, BlinkMacSystemFont, Segoe UI, Noto Sans, Helvetica, Arial, sans-serif"
  htmlLabels: true
  themeCSS: ".edgeLabel rect { opacity: 1 !important; } .labelBkg, .edgeLabel p { background-color: #FFFFFF !important; }"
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
    transitionColor: "#8895A9"
    transitionLabelColor: "#475569"
    noteBkgColor: "#F8FAFD"
    noteBorderColor: "#B9CBDF"
    noteTextColor: "#344C68"
  state:
    nodeSpacing: 60
    rankSpacing: 70
---
stateDiagram-v2
    state "healthy<br>HTTP 200" as healthy
    state "degraded<br>HTTP 200" as degraded
    state "unhealthy<br>HTTP 503" as unhealthy

    [*] --> healthy: Redis e calendário prontos
    healthy --> degraded: Redis caiu, cache válido
    degraded --> healthy: Redis voltou
    degraded --> unhealthy: cache expirou ou incompleto
    healthy --> unhealthy: calendário indisponível
    unhealthy --> healthy: Redis e calendário de volta

    classDef saudavel fill:#E8F7F2,stroke:#0F9F87,stroke-width:2px,color:#075E50
    classDef degradado fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef falha fill:#FDF3F4,stroke:#EBC4CB,stroke-width:1.5px,color:#9B3B4D
    class healthy saudavel
    class degraded degradado
    class unhealthy falha
```

## 🔌 Endpoints

Base de produção: **`https://api.quilez.cloud/b3datetime`**. Todas as rotas são `GET`, respondem JSON e não têm barra final (`/v1/hours/` responde `404`).

| Rota | Descrição | Códigos |
|------|-----------|---------|
| [`/v1/hours`](https://api.quilez.cloud/b3datetime/v1/hours) | Horários de abertura e fechamento | `200` `404` `502` `503` |
| [`/v1/hours/open`](https://api.quilez.cloud/b3datetime/v1/hours/open) | Só a abertura | `200` `404` `502` `503` |
| [`/v1/hours/close`](https://api.quilez.cloud/b3datetime/v1/hours/close) | Só o fechamento | `200` `404` `502` `503` |
| [`/v1/is-trading-day`](https://api.quilez.cloud/b3datetime/v1/is-trading-day) | Hoje é dia de negociação? | `200` `503` |
| [`/v1/trading-days`](https://api.quilez.cloud/b3datetime/v1/trading-days?start=2026-09-01&end=2026-09-30) | Dias de negociação (ou de não negociação) num período | `200` `400` `422` `503` |
| [`/v1/calendar-info`](https://api.quilez.cloud/b3datetime/v1/calendar-info) | Janela de datas coberta pelo calendário | `200` `503` |
| [`/v1/health`](https://api.quilez.cloud/b3datetime/v1/health) | Saúde da API e das dependências | `200` `503` |
| [`/`](https://api.quilez.cloud/b3datetime/) | Metadados, links e forma de autenticação | `200` |
| [`/docs`](https://api.quilez.cloud/b3datetime/docs) · [`/redoc`](https://api.quilez.cloud/b3datetime/redoc) · [`/openapi.json`](https://api.quilez.cloud/b3datetime/openapi.json) | Documentação interativa e schema OpenAPI | `200` |

Fora do contrato, para operação: **`GET /metrics`**, com as métricas no formato Prometheus. Vem desligado (`404`) e, quando ligado, exige um token Bearer. Ver [Métricas](#-métricas-metrics).

### `GET /v1/hours`

Horários de abertura e fechamento. As duas chaves são lidas numa **única operação atômica** (`MGET`), de modo que a resposta nunca combina um horário de abertura antigo com um de fechamento novo.

```bash
curl https://api.quilez.cloud/b3datetime/v1/hours
```

```json
{ "open": "10:00", "close": "17:00" }
```

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

resp = requests.get(f"{BASE_URL}/hours", timeout=10)
if resp.status_code == 200:
    hours = resp.json()
    print(f"Abertura {hours['open']}, fechamento {hours['close']}")
elif resp.status_code == 404:
    print("Redis no ar, mas os horários ainda não foram gravados:", resp.json()["detail"]["key"])
elif resp.status_code == 502:
    print("Valor gravado no Redis fora do formato HH:MM")
elif resp.status_code == 503:
    detail = resp.json()["detail"]
    print("Redis indisponível e sem cache válido:", detail["message"])
```

| Código | Situação |
|--------|----------|
| `200` | Valor obtido do Redis, ou do cache local com menos de 1 h |
| `404` | Redis **disponível**, mas a chave não existe — basta um `SET` |
| `502` | O valor armazenado no Redis não está no formato `HH:MM` |
| `503` | Redis indisponível e cache ausente ou expirado (o corpo informa `cache_age_seconds`) |

### `GET /v1/hours/open` · `GET /v1/hours/close`

Retornam apenas um dos horários. Mesmos códigos de `/v1/hours`.

```bash
curl https://api.quilez.cloud/b3datetime/v1/hours/open
# {"time":"10:00"}
curl https://api.quilez.cloud/b3datetime/v1/hours/close
# {"time":"17:00"}
```

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

abertura = requests.get(f"{BASE_URL}/hours/open", timeout=10).json()["time"]
fechamento = requests.get(f"{BASE_URL}/hours/close", timeout=10).json()["time"]
print(abertura, fechamento)  # 10:00 17:00
```

### `GET /v1/is-trading-day`

Verifica se **hoje** (no fuso `America/Sao_Paulo`) é dia de negociação na B3, considerando fins de semana e feriados do calendário BVMF.

```bash
curl https://api.quilez.cloud/b3datetime/v1/is-trading-day
```

```json
{ "date": "2026-09-04", "is_trading_day": true }
```

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

resp = requests.get(f"{BASE_URL}/is-trading-day", timeout=10)
resp.raise_for_status()  # 503 se a data atual estiver fora da janela do calendário
info = resp.json()
print(f"{info['date']}: {'pregão' if info['is_trading_day'] else 'sem pregão'}")
```

| Código | Situação |
|--------|----------|
| `200` | Verificação feita |
| `503` | Calendário indisponível, ou a data atual está fora da janela — nunca `false`, que seria indistinguível de um feriado legítimo |

### `GET /v1/trading-days`

Lista os dias de negociação (ou, com `exclude=true`, os dias **sem** negociação — fins de semana e feriados) de um período.

**Parâmetros**

| Parâmetro | Obrigatório | Descrição |
|-----------|-------------|-----------|
| `start` | sim | Data inicial, `YYYY-MM-DD` |
| `end` | sim | Data final, `YYYY-MM-DD`, maior ou igual a `start` |
| `exclude` | não | `true` lista os dias **sem** negociação; `false` (padrão) os dias **com** negociação |

**Restrições**

- O período deve estar **inteiramente** dentro da janela do calendário (`GET /v1/calendar-info`). Fora dela, a resposta é `400` — a API não devolve resultado parcial em silêncio.
- O intervalo máximo por requisição é `max_range_days` (3660 dias por padrão). Períodos maiores são rejeitados com `400`.

```bash
# Dias COM negociação em setembro de 2026
curl "https://api.quilez.cloud/b3datetime/v1/trading-days?start=2026-09-01&end=2026-09-30"

# Dias SEM negociação (feriados e finais de semana)
curl "https://api.quilez.cloud/b3datetime/v1/trading-days?start=2026-09-01&end=2026-09-30&exclude=true"
```

```json
["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04", "2026-09-08", "2026-09-09", "2026-09-10", "2026-09-11", "2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17", "2026-09-18", "2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24", "2026-09-25", "2026-09-28", "2026-09-29", "2026-09-30"]
```

```json
["2026-09-05", "2026-09-06", "2026-09-07", "2026-09-12", "2026-09-13", "2026-09-19", "2026-09-20", "2026-09-26", "2026-09-27"]
```

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

resp = requests.get(
    f"{BASE_URL}/trading-days",
    params={"start": "2026-09-01", "end": "2026-09-30"},
    timeout=10,
)
if resp.status_code == 400:
    # end < start, período fora da janela ou intervalo acima do máximo
    raise SystemExit(resp.json()["detail"]["message"])
resp.raise_for_status()  # 422 (data mal formada) e 503 (calendário indisponível)

pregoes = resp.json()
print(f"{len(pregoes)} pregões, o primeiro em {pregoes[0]} e o último em {pregoes[-1]}")

feriados = requests.get(
    f"{BASE_URL}/trading-days",
    params={"start": "2026-09-01", "end": "2026-09-30", "exclude": "true"},
    timeout=10,
).json()
print(f"{len(feriados)} dias sem pregão")
```

| Código | Situação |
|--------|----------|
| `200` | Lista obtida (pode ser vazia, por exemplo num fim de semana com `exclude=false`) |
| `400` | `end` < `start`, período fora da janela, ou intervalo acima do máximo |
| `422` | Formato de data inválido (ex.: `2026-13-01`) ou parâmetro obrigatório ausente |
| `503` | Calendário indisponível |

### `GET /v1/calendar-info`

Janela de datas que o calendário sabe responder. **Consulte este endpoint em vez de assumir uma data mínima fixa**: a janela é móvel (10 anos para trás por padrão) e se desloca conforme o tempo passa.

```bash
curl https://api.quilez.cloud/b3datetime/v1/calendar-info
```

```json
{
  "exchange": "BVMF",
  "coverage_start": "2016-09-04",
  "coverage_end": "2027-09-03",
  "first_session": "2016-09-05",
  "last_session": "2027-09-03",
  "sessions_count": 2730,
  "max_range_days": 3660
}
```

`coverage_*` é o intervalo respondível; `first_session`/`last_session` são o primeiro e o último **pregão** dentro dele. Os dois diferem quando a janela começa num feriado ou fim de semana.

```python
from datetime import date

import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

info = requests.get(f"{BASE_URL}/calendar-info", timeout=10).json()
inicio = date.fromisoformat(info["coverage_start"])
fim = date.fromisoformat(info["coverage_end"])
print(f"O calendário responde de {inicio} a {fim} ({info['sessions_count']} pregões)")
```

| Código | Situação |
|--------|----------|
| `200` | Limites obtidos |
| `503` | Calendário indisponível ou vazio |

### `GET /v1/health`

| Estado | HTTP | Situação |
|--------|------|----------|
| `healthy` | `200` | Redis conectado e calendário carregado |
| `degraded` | `200` | Redis desconectado, mas **ambas** as chaves têm cache local válido |
| `unhealthy` | **`503`** | Sem cache utilizável, cache expirado, ou calendário indisponível |

O `503` em `unhealthy` é o que permite ao `HEALTHCHECK` do Docker e a probes `httpGet` do Kubernetes detectarem a falha.

```bash
curl https://api.quilez.cloud/b3datetime/v1/health
```

```json
{
  "status": "healthy",
  "timestamp": "2026-09-04T18:54:25.506293-03:00",
  "redis_status": "connected",
  "cache": {
    "redis_connected": true,
    "open_cache_age_seconds": 0,
    "close_cache_age_seconds": 0,
    "open_cache_expired": false,
    "close_cache_expired": false,
    "cache_ttl_seconds": 3600
  },
  "calendar": {
    "available": true,
    "first_session": "2016-09-05",
    "last_session": "2027-09-03",
    "sessions_count": 2730
  }
}
```

`calendar.first_session` e `calendar.last_session` são o primeiro e o último **pregão** carregados — os mesmos de `GET /v1/calendar-info`. A janela (`coverage_start`) pode começar num fim de semana ou feriado; a primeira sessão, não.

```python
import requests

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"

resp = requests.get(f"{BASE_URL}/health", timeout=10)
saude = resp.json()  # o corpo vem nos dois casos, 200 e 503
print(resp.status_code, saude["status"], "| redis:", saude["redis_status"])
```

### `GET /`

Metadados, links para a documentação e para cada endpoint, e a forma de autenticação em vigor. Atrás do gateway os links já vêm com o prefixo. O campo `build` é o commit da imagem em execução: muda a cada deploy, enquanto `version` só muda nas releases.

```bash
curl https://api.quilez.cloud/b3datetime/
```

```json
{
  "name": "B3 DateTime API",
  "version": "2.2.1",
  "build": "4277699f1c2e9b3d5a7c6e8f0a1b2c3d4e5f6a7b",
  "description": "API para consultar horários e dias de operação da B3",
  "docs": {
    "swagger": "/b3datetime/docs",
    "redoc": "/b3datetime/redoc",
    "openapi": "/b3datetime/openapi.json"
  },
  "endpoints": {
    "hours": {
      "all": "/b3datetime/v1/hours",
      "open": "/b3datetime/v1/hours/open",
      "close": "/b3datetime/v1/hours/close"
    },
    "dates": {
      "is_trading_day": "/b3datetime/v1/is-trading-day",
      "trading_days": "/b3datetime/v1/trading-days?start=YYYY-MM-DD&end=YYYY-MM-DD&exclude=false",
      "calendar_info": "/b3datetime/v1/calendar-info"
    },
    "health": "/b3datetime/v1/health"
  },
  "authentication": {
    "required": false,
    "type": null,
    "header": null,
    "managed_by": "Kong Gateway"
  }
}
```

## 🐍 Cliente Python completo

Um cliente pequeno, síncrono, que trata os códigos de erro da API e reaproveita a conexão.

<details>
<summary><b>Cliente síncrono com <code>requests</code></b></summary>

```python
"""Cliente mínimo da B3 DateTime API (sem dependências além de requests)."""

from __future__ import annotations

from datetime import date

import requests


class B3DateTimeError(RuntimeError):
    """Erro devolvido pela API, com o código HTTP e a mensagem do corpo."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class B3DateTime:
    def __init__(
        self,
        base_url: str = "https://api.quilez.cloud/b3datetime/v1",
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()

    def _get(self, path: str, **params: str) -> object:
        resp = self.session.get(
            f"{self.base_url}{path}", params=params or None, timeout=self.timeout
        )
        if resp.ok:
            return resp.json()
        detail = resp.json().get("detail", {})
        message = detail.get("message") if isinstance(detail, dict) else str(detail)
        raise B3DateTimeError(resp.status_code, message or resp.reason)

    def hours(self) -> tuple[str, str]:
        """Abertura e fechamento como ("10:00", "17:00")."""
        body = self._get("/hours")
        return body["open"], body["close"]

    def is_trading_day(self) -> bool:
        """Se hoje (America/Sao_Paulo) é dia de negociação."""
        return bool(self._get("/is-trading-day")["is_trading_day"])

    def trading_days(self, start: date, end: date, *, exclude: bool = False) -> list[date]:
        """Dias com negociação no período — ou sem, com exclude=True."""
        body = self._get(
            "/trading-days",
            start=start.isoformat(),
            end=end.isoformat(),
            exclude="true" if exclude else "false",
        )
        return [date.fromisoformat(d) for d in body]

    def calendar_info(self) -> dict:
        """Janela coberta pelo calendário e limites de consulta."""
        return self._get("/calendar-info")


if __name__ == "__main__":
    api = B3DateTime()
    abertura, fechamento = api.hours()
    print(f"Pregão das {abertura} às {fechamento}")
    print("Hoje tem pregão" if api.is_trading_day() else "Hoje não tem pregão")
    pregoes = api.trading_days(date(2026, 9, 1), date(2026, 9, 30))
    print(f"Setembro de 2026 tem {len(pregoes)} pregões")
    try:
        api.trading_days(date(2001, 1, 1), date(2001, 1, 31))
    except B3DateTimeError as exc:
        print("Fora da janela, como esperado:", exc)
```

</details>

<details>
<summary><b>Variante assíncrona com <code>httpx</code></b></summary>

```python
import asyncio
from datetime import date

import httpx

BASE_URL = "https://api.quilez.cloud/b3datetime/v1"


async def main() -> None:
    async with httpx.AsyncClient(base_url=BASE_URL, timeout=10.0) as client:
        hours, today, info = await asyncio.gather(
            client.get("/hours"),
            client.get("/is-trading-day"),
            client.get("/calendar-info"),
        )
        for resp in (hours, today, info):
            resp.raise_for_status()
        print(hours.json(), today.json()["is_trading_day"], info.json()["coverage_end"])

        resp = await client.get(
            "/trading-days",
            params={"start": date(2026, 9, 1).isoformat(), "end": date(2026, 9, 30).isoformat()},
        )
        resp.raise_for_status()
        print(len(resp.json()), "pregões em setembro de 2026")


asyncio.run(main())
```

</details>

## 🔐 Autenticação

**Nenhuma no momento.** As requisições não precisam de header algum:

```bash
curl https://api.quilez.cloud/b3datetime/v1/hours
```

Quando o Kong Gateway passar a exigir o header `apikey` (plugin key-auth), a API é publicada com `API_KEY_REQUIRED=true`: o OpenAPI declara o esquema `ApiKeyAuth`, o Swagger UI exibe **Authorize** e `GET /` informa `authentication.required: true`. **A aplicação não valida chaves** — não há código de autenticação nos endpoints de negócio; quem valida é o Kong.

A única exceção é operacional: o [`GET /metrics`](#-métricas-metrics), fora do contrato, exige o token Bearer definido em `METRICS_TOKEN`.

## 📘 Documentação interativa

| Página | URL |
|--------|-----|
| Swagger UI | https://api.quilez.cloud/b3datetime/docs |
| ReDoc | https://api.quilez.cloud/b3datetime/redoc |
| Schema OpenAPI 3.1 | https://api.quilez.cloud/b3datetime/openapi.json |

- Os assets (Swagger UI 5.36.0, ReDoc 3.3.0, favicon) são **versionados em `src/b3datetime/static/assets/` e servidos pela própria API** — sem CDN, sem dependência de rede externa, sem risco de supply chain.
- **Compatíveis com CSP estrita.** As páginas não têm script nem estilo inline: a inicialização do Swagger UI fica em `static/assets/swagger-init.js`. O `/docs` funciona com `script-src 'self'; style-src 'self'`. O `/redoc` precisa de `style-src 'unsafe-inline'`, porque o ReDoc injeta estilos em tempo de execução. O ReDoc 3 é carregado como módulo ES, com a telemetria desligada (`disable-telemetry="true"`), e a busca dele roda na própria página, sem o worker `blob:` que obrigava o 2.x a ficar sem busca. Um teste em navegador real (Chromium) renderiza as duas páginas sob essa CSP a cada push, e contra a produção depois de cada deploy.
- As páginas referenciam `./static/…` e `./openapi.json` por caminhos **relativos**: o browser os resolve contra a URL pública, o que funciona atrás de qualquer prefixo de gateway.
- `openapi.json` traz `servers: [{"url": "/b3datetime"}]` quando `ROOT_PATH` está definido — é isso que faz o "Try it out" do Swagger chamar `/b3datetime/v1/...`.
- As URLs canônicas não têm barra final: `/docs/` responde `404`, e não um redirect.

## 🌐 Proxy reverso (Kong)

A API é publicada atrás do Kong Gateway sob o prefixo `/b3datetime`, informado à aplicação pela variável `ROOT_PATH`.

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
    nodeSpacing: 60
    rankSpacing: 70
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    browser("`**Navegador**
    GET /b3datetime/docs`")
    kong{"`**Kong**
    strip_path?`"}
    s1("`**path = /docs**
    root_path = /b3datetime`")
    s2("`**path = /b3datetime/docs**
    root_path = /b3datetime`")
    m1("`**Middleware**
    prefixa o path`")
    m2("`**Middleware**
    já prefixado, não altera`")
    router("`**Router**
    get_route_path → /docs`")
    pagina("`**Página**
    links relativos ./static e ./openapi.json`")
    assets("`**Navegador**
    resolve contra /b3datetime/docs`")

    browser --> kong
    kong -- "true, o padrão" --> s1 --> m1 --> router
    kong -- "false" --> s2 --> m2 --> router
    router --> pagina --> assets
    assets -- "busca os assets" --> kong
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class browser,assets entrada
    class kong gateway
    class s1,s2 externo
    class m1,m2 principal
    class router,pagina servico
```

- **`ROOT_PATH`** deve conter o prefixo (ex.: `/b3datetime`). Barra final é normalizada. O prefixo não pode coincidir com uma rota da própria API (`/v1`, `/docs`, `/redoc`, `/static`, `/openapi.json`).
- **Os dois modos do Kong funcionam.** Com `strip_path: true` (padrão) o prefixo chega removido e o `RootPathPrefixMiddleware` o recompõe no scope ASGI — o contrato ASGI exige que `path` comece com `root_path`, e o Starlette depende disso para casar rotas montadas; sem a recomposição, `/static/*` respondia `404` e a documentação ficava em branco. Com `strip_path: false` (ou `uvicorn --root-path`) o prefixo já vem no caminho e nada é alterado.
- **Barra final não redireciona**: `/docs/` e `/v1/hours/` respondem `404`. O redirecionamento anterior era montado com o header `Host` recebido do proxy e apontava para o endereço interno do upstream.
- O container roda o uvicorn com `--proxy-headers --forwarded-allow-ips "*"`, para que `X-Forwarded-Proto` e `X-Forwarded-For` sejam respeitados.
- **CORS deve ser configurado em uma única camada.** A aplicação emite CORS permissivo (`GET`/`OPTIONS`, sem credenciais); se o Kong também tiver o plugin de CORS ativo, os headers duplicados fazem o browser rejeitar a resposta.

<details>
<summary><b>Configuração declarativa de referência (Kong 3.x)</b></summary>

```yaml
_format_version: "3.0"
services:
  - name: b3datetime
    url: http://b3datetime:8000        # o container, na rede interna
    routes:
      - name: b3datetime
        paths: ["/b3datetime"]
        strip_path: true               # true ou false: os dois funcionam
        preserve_host: false
    # plugins:
    #   - name: key-auth               # quando for ativado, publique a API com API_KEY_REQUIRED=true
    #     config: { key_names: ["apikey"], hide_credentials: true }
```

Variáveis do container: `ROOT_PATH=/b3datetime` e `REDIS_URL_ENV=redis://<host>:6379`.

</details>

## ⚙️ Configuração

Todas as variáveis são lidas do ambiente (ou de um `.env` local) pelo `pydantic-settings`; nomes são case-insensitive.

| Variável | Descrição | Padrão |
|----------|-----------|--------|
| `REDIS_URL_ENV` | URL de conexão do Redis (nome preferencial) | `redis://localhost:6379` |
| `REDIS_URL` | Alternativa aceita, com precedência **menor** que `REDIS_URL_ENV` | — |
| `REDIS_KEY_OPEN` | Chave Redis do horário de abertura | `b3:trading:hours:open` |
| `REDIS_KEY_CLOSE` | Chave Redis do horário de fechamento | `b3:trading:hours:close` |
| `REDIS_RECONNECT_INTERVAL_SECONDS` | Intervalo mínimo entre tentativas de reconexão | `30` |
| `REDIS_SOCKET_TIMEOUT_SECONDS` | Timeout de socket do Redis | `5` |
| `CACHE_TTL_SECONDS` | Validade do cache local, em segundos | `3600` |
| `TIMEZONE` | Timezone das operações | `America/Sao_Paulo` |
| `EXCHANGE_NAME` | Bolsa do `exchange_calendars` | `BVMF` |
| `CALENDAR_START_OFFSET_YEARS` | Anos para trás na construção do calendário | `10` |
| `MAX_RANGE_DAYS` | Intervalo máximo em `/v1/trading-days` | `3660` |
| `ROOT_PATH` | Prefixo do proxy reverso (ex.: `/b3datetime`) | vazio |
| `API_KEY_REQUIRED` | Só documentação: declara o esquema `apikey` no OpenAPI e em `GET /` | `false` |
| `METRICS_TOKEN` | Liga `GET /metrics` e é o token Bearer que ele exige (≥ 32 caracteres; ver [Métricas](#-métricas-metrics)) | vazio (desligado) |
| `API_TITLE` | Título exibido na documentação | `B3 DateTime API` |
| `API_DESCRIPTION` | Descrição (Markdown) exibida na documentação | texto padrão |
| `API_VERSION` | Versão anunciada — **não altere**: é sincronizada pela release | `2.2.1` |

`REDIS_URL` é aceito porque é o nome que Heroku, Railway, Render, Fly.io e templates de `docker-compose` injetam automaticamente. Quando as duas estão definidas, **`REDIS_URL_ENV` vence**.

O arquivo [`.env.example`](.env.example) lista todas as variáveis com os valores padrão; `cp .env.example .env` é um ponto de partida seguro.

## 💾 Cache e fallback

1. **Leitura primária**: um único `MGET` no Redis
2. **Cache local**: se o Redis falhar, usa o valor em memória enquanto tiver menos de 1 hora
3. **Erro 503**: Redis indisponível e cache ausente ou expirado

O cliente Redis **nunca é descartado**: se o Redis estiver fora no start do processo e voltar depois, a API se recupera sozinha, sem restart. As tentativas de reconexão são espaçadas por `REDIS_RECONNECT_INTERVAL_SECONDS`, e é o polling de `/v1/health` pelo orquestrador que costuma disparar a recuperação.

## 📈 Métricas (`/metrics`)

A API expõe as próprias métricas em **`GET /metrics`**, no formato do Prometheus (texto clássico ou OpenMetrics, negociado pelo `Accept`). Qualquer coletor compatível as lê: Prometheus, Grafana Alloy, OpenTelemetry Collector, VictoriaMetrics etc. **A referência completa está em [`docs/METRICAS.md`](docs/METRICAS.md)**: configuração, autenticação, exemplos de coletor, catálogo de cada série, PromQL e alertas.

**Configuração.** O endpoint vem **desligado** (`404`, igual a uma rota inexistente). Para ligá-lo, passe um token ao container:

```bash
openssl rand -hex 32          # gere o token e guarde-o no cofre de segredos
docker run -d -p 8000:8000 -e REDIS_URL_ENV=redis://redis-host:6379 \
  -e METRICS_TOKEN="<o token gerado>" b3datetime:latest

curl -s -H "Authorization: Bearer <o token gerado>" http://localhost:8000/metrics
```

| Requisição | Resposta |
|---|---|
| `METRICS_TOKEN` ausente, vazio ou inválido (< 32 caracteres ou fora do alfabeto da RFC 6750) | `404`. A API sobe normalmente e o log do arranque diz o motivo, nunca o valor |
| Sem `Authorization: Bearer <token>`, ou com o token errado | `401` com `WWW-Authenticate: Bearer realm="metrics"` |
| Com o token certo | `200` com a exposição e `Cache-Control: no-store` |

**O que é exposto:**

- **HTTP:** `b3datetime_http_requests_total` e o histograma `b3datetime_http_request_duration_seconds`, por método, **template** de rota (nunca o caminho cru; caminho desconhecido vira `<unmatched>`) e status. Mais `b3datetime_http_requests_in_progress`.
- **Redis e cache:** `b3datetime_redis_up`, tentativas de conexão, erros de leitura, fallbacks do cache local (`served`, `expired` ou `missing`) e a idade do cache comparada ao TTL.
- **Calendário:** `b3datetime_calendar_up`, sessões carregadas e as pontas da janela coberta.
- **Build:** `b3datetime_build_info{version, build}`, o mesmo `build` de `GET /`.
- **Processo e runtime:** as séries padrão `process_*` (CPU, memória, descritores, arranque) e `python_*` (versão, GC).

**Em produção**, prefira coletar direto no container (`http://<container>:8000/metrics`), pela rede interna, e bloquear `/b3datetime/metrics` na borda. Pelo gateway, o endpoint também responde, nas duas formas do Kong, e o token passa a ser a única barreira. `/metrics` fica fora do OpenAPI e do Swagger: é endpoint de operação, não parte do contrato.

## 🐳 Docker

```bash
docker build -t b3datetime:latest .

docker run -d \
  -p 8000:8000 \
  -e REDIS_URL_ENV=redis://redis-host:6379 \
  -e ROOT_PATH=/b3datetime \
  --name b3datetime \
  b3datetime:latest
```

- A imagem é **multi-arch** (linux/amd64 e linux/arm64), roda como usuário sem privilégios (`app`, uid 1001) e não contém `pip`, `setuptools` nem `wheel`.
- A base é a **`python:3.15-slim` oficial (Debian 13), fixada por digest**: o Dependabot propõe o digest novo toda semana e o PR passa pelo CI antes de ser adotado. O build ainda aplica `apt-get upgrade` com o cache dessa camada invalidado a cada execução do CI, para que correções publicadas depois do digest entrem na imagem ([#113](https://github.com/rlquilez/b3datetime/issues/113)).
- O userland Debian traz CVEs que o Debian ainda não corrigiu (190 na medição de #113, nenhum na camada Python), em binários que a aplicação nunca executa. O Trivy **bloqueante** reprova o build em qualquer CRITICAL/HIGH **com correção publicada**. O relatório enviado ao code scanning mostra só o que tem correção, para não repetir os alertas permanentes que, entre [#39](https://github.com/rlquilez/b3datetime/issues/39) e a v2.2.0, levaram a imagem para Alpine.
- O `HEALTHCHECK` consulta `/v1/health` a cada 30 s; como `unhealthy` responde `503`, o Docker marca o container como `unhealthy` de verdade.
- Tags publicadas pelo CI: `latest` (a `main`) e `sha-<7 caracteres>` por commit. Quando a versão muda, o job `release` adiciona `X`, `X.Y` e `X.Y.Z` ao mesmo manifest, pelo digest que acabou de ser publicado, sem rebuild.

### Docker Compose

```yaml
services:
  redis:
    image: redis:8.10-alpine
    ports: ["6379:6379"]

  b3datetime:
    build: .
    ports: ["8000:8000"]
    environment:
      - REDIS_URL_ENV=redis://redis:6379
    depends_on: [redis]
```

## 💻 Desenvolvimento local

### Pré-requisitos

- **Python 3.15** — a versão da imagem de produção e a única em que a suíte é executada
- Redis (opcional — a suíte de testes usa `fakeredis`)

```bash
git clone https://github.com/rlquilez/b3datetime.git
cd b3datetime

python3.15 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements-dev.txt
cp .env.example .env

uvicorn --app-dir src --factory b3datetime.main:create_app --reload --port 8000
# ou: PYTHONPATH=src python -m b3datetime
```

Documentação local: http://localhost:8000/docs · http://localhost:8000/redoc · http://localhost:8000/openapi.json

Sem um Python 3.15 instalado, tudo roda em Docker, sobre a mesma base da imagem de produção (`python:3.15-slim`):

```bash
docker run --rm -v "$PWD":/app -w /app python:3.15-slim sh -c \
  'pip install -q -r requirements-dev.txt && ruff check . && ruff format --check . && mypy && python -m pytest'
```

No contêiner, os testes que precisam de Redis, de navegador ou de `git` (o gate dos diagramas) são pulados, com o motivo no relatório. O CI roda cada um deles no seu próprio job.

### Preparando o Redis

```bash
redis-cli SET b3:trading:hours:open "10:00"
redis-cli SET b3:trading:hours:close "17:00"
```

Se as chaves não existirem, `/v1/hours` responde **404** (e não 503): o Redis está no ar, falta apenas o valor.

### Qualidade

```bash
ruff check .            # lint (pyflakes, bugbear, bandit, pylint, complexidade, FastAPI, código comentado...)
ruff format .           # formatação
mypy                    # tipagem strict em src/, scripts/ e tests/ (alvos e modo vêm do pyproject)
pytest                  # testes + coverage (mínimo de 90%)
pytest -m "not slow"    # pula os testes que constroem o calendário real

# Diagramas Mermaid (job "Documentação · diagramas"): Node ≥ 22 e o Chromium do Playwright
npm ci --prefix tests/docs --ignore-scripts      # o mermaid.js da versão do GitHub e o Agentic Mermaid
pytest tests/docs -m "not e2e" --no-cov          # design system, Agentic Mermaid e render claro/escuro
```

## 🧪 Testes

A suíte cobre 100% das linhas de `src/b3datetime/` e é organizada em **blocos**: cada bloco é um diretório em `tests/` e um job próprio no pipeline. A arquitetura completa — o racional de cada bloco, os diagramas e os tripwires — está em **[`tests/README.md`](tests/README.md)**.

| Diretório | Bloco (job no CI) | O que cobre | Como |
|-----------|-------------------|-------------|------|
| `tests/unit/` | Testes · unitários | `Settings`, `RedisService`/`RedisCache`, `TradingCalendar`, middleware, tabela-verdade do health, validação de período, scripts de gate | `fakeredis`, relógio injetado (`now_fn`), calendário sintético; sem I/O |
| `tests/api/` | Testes · componente | Todos os endpoints e páginas, cada código documentado, contrato do OpenAPI, os três modos de proxy, CORS | `httpx.ASGITransport` sobre a app real, sem lifespan e sem I/O |
| `tests/integration/` | Testes · integração | Redis real, calendário BVMF real (2017–2025 contra as regras da B3), lifespan real e a app inteira com tudo real | Redis em `localhost:6379`, **db 15** |
| `tests/property/` | Testes · property-based | Propriedades sobre **toda** entrada gerada: a redação da URL do Redis nunca vaza, `HH:MM` aceito só em ASCII, partição do calendário, middleware, máquina de estados do cache (inclusive na virada do horário de verão) e o fuzzing da API inteira pelo contrato | Hypothesis (500 exemplos por propriedade no CI) e Schemathesis |
| `tests/architecture/` | Arquitetura · import-linter + regras | Camadas e dependências entre módulos, import sem I/O (audit hook) e as convenções do projeto sobre a AST | import-linter e pytest |
| `tests/e2e/` | E2E · contrato 100% | **100% dos endpoints publicados**, contra a imagem real: toda resposta documentada de toda operação, as consultas e a documentação | containers com Redis real e o calendário BVMF real; fora da execução padrão (`-m e2e`) |
| `tests/dast/` | DAST · OWASP ZAP | **Varredura ativa** da imagem real: toda operação do contrato, `/docs`, `/redoc` e os assets JavaScript vendorizados | ZAP (Automation Framework) na rede de `tests/stack/compose.yaml`, com Redis semeado e `ROOT_PATH` |
| `tests/docs/` | Documentação · diagramas | **Todo diagrama Mermaid** dos `.md` e os modelos da skill: design system no código-fonte, Agentic Mermaid e o render fiel ao GitHub nos modos claro e escuro | mermaid.js na versão do GitHub (12.1) no Chromium, contraste medido contra a superfície pintada; fora da execução padrão (`-m diagramas`) |
| `tests/load/` | Performance · k6 | **Carga concorrente** na imagem real: todas as operações a taxa constante, o pior caso de `/v1/trading-days` em paralelo e o health medido durante os dois | k6 na mesma stack; o health sob carga não pode ficar mais de 5× mais lento que o ocioso |

A cobertura de cada bloco é parcial; o job **Cobertura · combinada** soma os blocos, aplica o gate de 90% e reprova se qualquer teste tiver sido pulado.

Pontos de desenho que valem conhecer:

- **Três modos de proxy.** A fixture parametrizada `proxy_mode` roda os testes de páginas, assets e endpoints sem proxy, atrás do Kong com `strip_path: true` e com `strip_path: false`; `ProxyMode.upstream()` converte um caminho público no que a aplicação realmente recebe. Foi a ausência dessa parametrização que deixou o `/docs` quebrar em produção com a suíte verde.
- **Assets resolvidos como o browser resolve.** O teste lê os `href`/`src`/`spec-url`/`url` do HTML de `/docs` e `/redoc`, resolve cada um contra a URL pública e exige `200` com o content-type certo.
- **Contrato do OpenAPI derivado das rotas.** O conjunto de `paths` vem de `app.routes`; uma rota nova sem documentação — ou sem entrada na tabela de códigos esperados — falha o teste.
- **`fakeredis`, não um stub.** Um dict devolve `None` onde o Redis real devolve `""`; o `FakeServer.connected` permite simular "o Redis caiu e voltou".
- **Relógio injetado** no `RedisCache`, `freezegun` só no nível da API, `Settings(_env_file=None)` em toda fixture.
- **Smoke test da imagem real.** `scripts/smoke_image.sh` sobe o container construído sem Redis, depois com Redis real e `ROOT_PATH`, e verifica todas as páginas, assets e endpoints nas duas formas de caminho, barra final, casos negativos e o `HEALTHCHECK`. É o mesmo script que o CI executa:

```bash
docker build -t b3datetime:ci . && IMAGE=b3datetime:ci scripts/smoke_image.sh
```

### E2E: 100% dos endpoints publicados

`tests/e2e/` roda contra a **imagem Docker real**, com Redis real e o calendário BVMF real, e cobre tudo o que a aplicação publica. O job `e2e` do CI a executa a cada push, e nenhuma imagem é publicada sem ela.

Os ambientes são quatro, em containers que sobem juntos e são removidos no fim:

| Ambiente | Configuração | Para quê |
|---|---|---|
| `principal` | Redis semeado e `ROOT_PATH`, como em produção atrás do Kong | consultas de sucesso, `400`, `422`, e `404`/`502` trocando chaves do Redis |
| `sem_redis` | Redis inalcançável | `503` dos horários e health `unhealthy` |
| `sem_calendario` | bolsa inexistente, então o calendário não é construído | `503` dos endpoints de datas e health com `{"available": false}` |
| `redis_tardio` | o Redis só sobe no meio do teste | recuperação **sem restart** |

- **Cobertura de 100% garantida por teste.** Cada caso é um par (operação, código). Um teste compara o conjunto de pares documentados no `/openapi.json` **servido pelo container** com o conjunto coberto e exige que sejam iguais. Hoje são **8 operações e 23 pares**. Uma rota ou um código novo sem caso E2E reprova o pipeline.
- **Toda resposta é validada contra o contrato.** Com `schema` documentado, por JSON Schema 2020-12, o dialeto do OpenAPI 3.1. Só com exemplo (os envelopes de erro), pela forma do exemplo: nenhum campo fora do documentado, os mesmos tipos e a mesma categoria de `error`.
- **As consultas respondem o que é verdade:**
  - num ano completo, nenhum pregão em fim de semana, nos feriados nacionais, em 24 e 31/12, no Carnaval, na Sexta-feira Santa ou em Corpus Christi;
  - `exclude=true` é o complemento exato;
  - `sessions_count` bate com a soma de `/v1/trading-days` sobre toda a janela;
  - o health concorda com `/v1/calendar-info`;
  - `/v1/is-trading-day` concorda com `/v1/trading-days`;
  - `GET /` anuncia exatamente o que o OpenAPI publica;
  - `/v1/hours` reflete o Redis ao vivo.
- **Documentação:** `/docs`, `/redoc` e `/openapi.json` respondem, e todo asset que o navegador buscaria também, sem nenhuma dependência de CDN.

A suíte usa o Docker local e fala com os containers por portas publicadas em `127.0.0.1`, então precisa de um Python 3.15 no host:

```bash
docker build -t b3datetime:e2e .
E2E_IMAGE=b3datetime:e2e python -m pytest -m e2e tests/e2e --no-cov
```

Com `E2E_BASE_URL`, a mesma suíte roda contra uma API já no ar, só com o que lê. O que exige controlar o Redis ou outros ambientes é pulado:

```bash
E2E_BASE_URL=https://api.quilez.cloud/b3datetime python -m pytest -m e2e tests/e2e --no-cov
```

## 🔁 Qualidade e CI/CD

Pipeline em [`.github/workflows/ci.yml`](.github/workflows/ci.yml), disparado em push na `main`, em pull request e manualmente.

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
    rankSpacing: 30
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    subgraph estatica["Estática"]
        direction LR
        lint("`**Lint e tipos**
        ruff · mypy · infra`") ~~~ arq("`**Arquitetura**
        camadas · código morto`")
        sast("`**Segurança**
        SAST · SCA · segredos`") ~~~ seg("`**Contrato e docs**
        oasdiff · diagramas`")
    end
    subgraph processo["Testes em processo"]
        blocos("`**Blocos**
        unitários · componente
        integração · property`")
    end
    subgraph consolidacao["Consolidação"]
        direction LR
        cov("`**Cobertura**
        combinada ≥ 90% · tripwires`") --> sonar("`**SonarQube**
        quality gate`")
        mut("`**Mutação**
        mutmut ≥ 99%`") ~~~ sonar
    end
    subgraph imagem["A imagem"]
        direction LR
        dv("`**Build**
        smoke · Trivy`") --> e2e("`**E2E**
        100% do contrato`")
        dv --> dast("`**DAST**
        ZAP ativo`")
        dv --> perf("`**Performance**
        k6`")
    end
    subgraph entrega["Entrega"]
        direction LR
        ok(["`**ci-ok**`"]) --> pub("`**docker-publish**
        latest · sha-abc1234`")
        pub --> rel("`**Release**
        versão nova`")
        pub --> sbom("`**SBOM**`")
        pub --> pos("`**Pós-deploy**
        build · E2E · ZAP · headers`")
    end

    estatica & processo --> consolidacao --> imagem --> entrega
    classDef dados fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gate fill:#FFFFFF,stroke:#334155,stroke-width:2px,color:#334155
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class lint,arq,sast,seg gateway
    class blocos servico
    class cov,sonar,mut dados
    class dv,e2e,dast,perf,pub,rel,sbom principal
    class ok gate
    class pos externo
    style estatica fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    style processo fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
    style consolidacao fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    style imagem fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
    style entrega fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
```

| Etapa | Ferramenta | Observação |
|-------|-----------|------------|
| Lint e formatação | ruff | famílias do pyflakes/pycodestyle ao pylint, mccabe (complexidade ≤ 10), FastAPI, código comentado e `banned-api`: todo "agora" passa por `get_current_datetime()` |
| Arquitetura | import-linter + `tests/architecture` | camadas, routers independentes, domínio sem framework web, dependências confinadas, sem ciclos; import sem I/O provado por audit hook; convenções do projeto sobre a AST |
| Mutação | mutmut | score ≥ 99% (hoje 99,92%: 1210 de 1211 mutantes mortos; o restante é um equivalente documentado); bloqueante |
| Código morto | vulture, deptry, pytest-deadfixtures | funções/atributos sem uso, dependências sem uso ou não declaradas, fixtures órfãs |
| Lint de infraestrutura | actionlint, hadolint, shellcheck | workflows (inclusive o shell de cada `run:`), Dockerfiles e scripts |
| Tipagem | mypy **strict** + plugin do pydantic | em `src/`, `scripts/` e `tests/` |
| Testes por bloco | pytest em Python 3.15 (o runtime da imagem): unitários, componente e integração (com Redis real), um job cada | ver [`tests/README.md`](tests/README.md) |
| Cobertura combinada | `coverage combine` dos blocos | gate de 90% sobre a soma; tripwires: caminhos relativos no `coverage.xml` (senão o Sonar reporta 0%), nenhum teste pulado, nenhum bloco vazio |
| SAST | bandit, CodeQL (Python e os próprios workflows), zizmor | zizmor audita os workflows: injeção de template, permissões, credencial persistida, action sem pin por SHA, cache envenenável, ações com vulnerabilidade conhecida |
| CVEs em dependências | pip-audit, dependency-review | |
| Segredos | gitleaks | histórico inteiro |
| Diagramas | `tests/docs`: mermaid.js 12.1 no Chromium e Agentic Mermaid | todo diagrama dos `.md` renderizado como o GitHub renderiza, no fundo claro e no escuro: texto ≥ 4,5:1 contra a superfície pintada, linhas ≥ 3:1, corpo efetivo ≥ 14 px na coluna real do GitHub, nada cortado; frontmatter e paleta do design system ([skill `mermaid-design`](.claude/skills/mermaid-design/SKILL.md)); capturas publicadas como artefato |
| Contrato | oasdiff | `tests/contract/openapi.json` (snapshot do contrato, versionado) contra o da última release: breaking change sem bump de MAJOR reprova |
| Filesystem e imagem | Trivy | `CRITICAL`/`HIGH` reprovam |
| Smoke test | `scripts/smoke_image.sh` | container real, com e sem prefixo, Redis real e `HEALTHCHECK` |
| E2E | `pytest -m e2e tests/e2e` contra a imagem | 100% das respostas documentadas das 8 operações, consultas e documentação; nenhum teste pode ser pulado |
| DAST | OWASP ZAP (`tests/dast/plano-imagem.yaml`) | varredura ativa contra a imagem verificada; toda operação do contrato tem de ser alcançada com 2xx; alerta Low ou acima reprova, e cada filtro é justificado no plano |
| Performance | k6 (`tests/load/smoke.js`) | carga a taxa constante contra a imagem verificada: nenhuma falha, nenhuma iteração descartada, p95 por endpoint abaixo do limiar e health sob carga até 5× o ocioso do mesmo run |
| Qualidade | SonarQube | quality gate **bloqueante**: coverage, duplicação e issues em código novo |
| Publicação | imagem multi-arch + SBOM | só em push na `main`, só com tudo verde |
| Release | tag, retag da imagem e GitHub Release | automática quando a `api_version` do commit publicado ainda não tem Release |
| Pós-deploy | `GET /` (`build`), E2E em modo URL, ZAP passivo, `scripts/cabecalhos_da_borda.py` | depois do pull automático: espera a produção servir o commit, roda a suíte de leitura e a varredura passiva contra a URL pública e confere os headers de segurança da borda; fora do `ci-ok` |

- `ci-ok` é o único check agregador, e o `docker-publish` depende dele: nenhuma imagem é publicada sem **todos** os blocos aprovados — lint, tipagem, testes, diagramas, SAST, SCA, segredos, smoke, E2E, DAST, performance, scan da imagem e quality gate. Em push, um bloco pulado também reprova; o resumo do run traz a tabela de blocos com o resultado de cada um.
- Actions fixadas por SHA de commit (com a versão em comentário, atualizada pelo Dependabot), `persist-credentials: false` em todo checkout e `timeout-minutes` em todo job.
- É o **único workflow** do repositório: não há gatilho de tag. A release é um job do próprio `ci.yml` que roda depois da publicação (ver [Versionamento e Release](#️-versionamento-e-release)).
- Em PRs do Dependabot o job do SonarQube é pulado (o PR não recebe os secrets); o restante roda normalmente.
- **Secrets necessários:** `GIT_REGISTRY`, `GIT_OWNER`, `GIT_REGISTRY_USER`, `GIT_REGISTRY_PASSWORD`, `SONAR_TOKEN`, `SONAR_HOST_URL`.

## 🏷️ Versionamento e Release

O projeto segue [SemVer](https://semver.org/lang/pt-BR/) e [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/). A regra que decide o incremento é **"um cliente existente precisa mudar alguma coisa?"** — mudança de código HTTP é MAJOR mesmo quando o código antigo estava errado; endpoint ou campo novo é MINOR; correção sem mudança de contrato é PATCH.

A versão vive em `src/b3datetime/config.py` (`api_version`) e é copiada em três lugares que precisam concordar: `pyproject.toml`, o cabeçalho deste README e a seção do `CHANGELOG.md`. Os testes de `tests/unit/test_config.py` impõem a sincronia e exigem que a seção do CHANGELOG da versão não esteja vazia — no job `test`, antes de qualquer publicação.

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
    nodeSpacing: 36
    rankSpacing: 50
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart TB
    subgraph manual["Na máquina de quem publica"]
        direction LR
        versao("`**Sincronizar a versão**
        config · pyproject
        README · CHANGELOG`") --> commit("`**Commit de release**
        chore(release): vX.Y.Z`") --> push("`**Push na main**`")
    end
    subgraph automatico["No CI, sem intervenção"]
        direction LR
        pipeline("`**CI**
        testes · scans · imagem`") --> nova{"`**Versão nova?**`"}
        nova -- "sim" --> cria("`**Job release**
        tag · retag · Release`")
        nova -- "não" --> nada("`**Nada a fazer**`")
    end

    manual --> automatico
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gate fill:#FFFFFF,stroke:#334155,stroke-width:2px,color:#334155
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class versao,commit entrada
    class push gateway
    class pipeline servico
    class nova gate
    class cria principal
    class nada externo
    style manual fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    style automatico fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
```

**Não existe tag manual.** O commit de release na `main` basta: o job `release` do CI lê a `api_version`, e se ela ainda não tem Release cria a tag `vX.Y.Z` naquele commit, adiciona `X.Y.Z`, `X.Y` e `X` ao manifest que o `docker-publish` acabou de enviar (pelo digest, sem rebuild) e publica a Release com a seção do CHANGELOG. Em qualquer outro push, a versão já tem Release e o job não faz nada. Se ele falhar no meio, "Re-run failed jobs" retoma do ponto em que parou: todos os passos são idempotentes. O passo a passo completo está na skill [`release`](.claude/skills/release/SKILL.md).

## 🛡️ Segurança

- **Sem autenticação nos endpoints de negócio** por desenho: quem valida chaves é o gateway. `API_KEY_REQUIRED` só documenta.
- Imagem sobre `python:3.15-slim` fixada por digest, com usuário sem privilégios, sem `pip`/`setuptools`/`wheel`, patches do sistema (`apt-get upgrade`) aplicados a cada build e varrida pelo Trivy a cada CI.
- Assets da documentação versionados e servidos localmente (sem CDN, sem SRI para gerenciar); o diretório servido contém só os assets, nunca código Python. Nenhum gerenciador de pacotes os instala, então a vigilância tem três partes. O **DAST** (OWASP ZAP, regra *Vulnerable JS Library*) apontou o DOMPurify vulnerável dentro do Swagger UI 5.17.14 (#69) e, de novo, dentro do 5.33.0, quando o ZAP 2.17.1 atualizou suas assinaturas (#105). Um **teste** fixa a versão do DOMPurify embutido em cada bundle, que o ZAP nem sempre reconhece. E um **manifesto só para o Dependabot** (`tests/assets_vendorizados/package.json`) faz ele abrir PR quando sai versão nova do Swagger UI ou do ReDoc. A [#111](https://github.com/rlquilez/b3datetime/issues/111) acompanha os advisories que restam abaixo do DOMPurify 3.5.
- **Headers de segurança na borda.** Ficam no Cloudflare (*Transform Rules → Modify Response Header*, ação **Set**), em três regras, uma por forma de resposta:

  | Regra | Caminhos | `Content-Security-Policy` |
  |---|---|---|
  | API | tudo em `/b3datetime`, exceto as duas páginas abaixo | `default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'` |
  | Swagger UI | `/b3datetime/docs` | `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; upgrade-insecure-requests` |
  | ReDoc | `/b3datetime/redoc` | a do Swagger UI com `style-src 'self' 'unsafe-inline'` |

  Nas três também vão `Strict-Transport-Security: max-age=15552000; includeSubDomains; preload`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` e `X-Content-Type-Options: nosniff`. Nenhuma página executa script inline. O único `'unsafe-inline'` é o de estilos no `/redoc`, porque o ReDoc injeta estilos em tempo de execução. O pós-deploy confere os **valores** a cada deploy (`scripts/cabecalhos_da_borda.py`, obrigatório): uma regra desfeita no Cloudflare reprova o pipeline.
- **Varredura dinâmica (DAST)** a cada push: o ZAP ataca a imagem verificada antes de qualquer publicação. Os headers de segurança da resposta (CSP, `X-Frame-Options`, HSTS, `Referrer-Policy`) são responsabilidade da borda (Cloudflare), não da aplicação, e o job de pós-deploy confere os **valores** deles na produção a cada deploy.
- **`GET /metrics` protegido por token** (`METRICS_TOKEN`, ≥ 32 caracteres, comparado em tempo constante) e desligado por padrão. O token só é aceito no header, nunca em query string, e não aparece em log nem no `repr` das settings. Detalhes em [`docs/METRICAS.md`](docs/METRICAS.md#segurança).
- CORS sem credenciais e só para métodos de leitura; redirecionamentos que expunham o host interno do upstream foram eliminados.
- A URL do Redis é redigida nos logs (senha nunca aparece); dependências pinadas e auditadas por pip-audit, dependency-review e Dependabot; código analisado por bandit, CodeQL e SonarQube; segredos varridos por gitleaks.
- Encontrou uma vulnerabilidade? Abra um [report privado](https://github.com/rlquilez/b3datetime/security/advisories/new) no GitHub em vez de uma issue pública.

## 📝 Limitações e considerações

- **Janela de datas**: o calendário cobre uma janela móvel (10 anos para trás por padrão). Consulte `GET /v1/calendar-info` — não há data mínima fixa.
- **Intervalo máximo**: `/v1/trading-days` aceita no máximo `MAX_RANGE_DAYS` dias por requisição.
- **Timezone**: todas as operações usam `America/Sao_Paulo`.
- **Cache TTL**: o cache local expira em 1 hora.
- **Horários estáticos**: os horários vindos do Redis não consideram pregões especiais.

## 🔄 Migração da v1 para a v2

A v2.0.0 corrige respostas que antes eram silenciosamente erradas. As mudanças de contrato:

| Endpoint | Antes (v1) | Agora (v2) | Por quê |
|----------|-----------|-----------|---------|
| `/v1/hours*` | `503` quando a chave não existia | **`404`** | O Redis estava no ar; dizer "indisponível" mandava o operador depurar rede e DNS quando faltava um `SET` |
| `/v1/hours*` | `200` com valor fora de `HH:MM` | **`502`** | Valor inválido no Redis não deve ser servido como válido |
| `/v1/health` | `200` mesmo em `unhealthy` | **`503`** em `unhealthy` | Com 200 em todos os estados, o `HEALTHCHECK` e as probes nunca detectavam falha |
| `/v1/health` | `degraded` com cache expirado | `unhealthy` | `/v1/hours` já respondia 503 no mesmo estado; os dois endpoints se contradiziam |
| `/v1/trading-days` | `200 []` fora da janela | **`400`** | Devolvia lista vazia, afirmando que a bolsa não operou no período |
| `/v1/trading-days` | `200` com todos os dias, em `exclude=true` | **`400`** | Marcava o período inteiro como sem negociação |
| `/v1/trading-days` | intervalo ilimitado | **`400`** acima de `MAX_RANGE_DAYS` | Um único request consumia ~77 s de CPU e ~117 MB |
| `/v1/trading-days` | `400` para data mal formada | **`422`** | Convenção do FastAPI para erro de validação |

**Ações necessárias:**
1. Trate `404` e `502` em `/v1/hours*` (antes tudo era `503`).
2. Ajuste monitoramento que dependa de `/v1/health` responder `200` — `unhealthy` agora é `503`.
3. Substitua qualquer data mínima fixa (`2006-01-01`) por uma consulta a `GET /v1/calendar-info`.
4. Divida consultas com intervalo acima de `MAX_RANGE_DAYS`.

## 🤝 Contribuindo

1. **Abra uma Issue** descrevendo contexto, objetivo e critérios de aceite antes de codar.
2. **Commits** seguem [Conventional Commits](https://www.conventionalcommits.org/pt-br/) em português — `feat:`, `fix:`, `docs:`, `test:`, `ci:`, `chore:`, `refactor:`, `style:` — e referenciam a Issue com `Refs #N`.
3. **Barra de qualidade**: `ruff check`, `ruff format --check`, `mypy` (strict) e `pytest` verdes; nenhuma issue nova no SonarQube; toda correção de defeito vem com um teste de regressão nomeado.
4. **Idioma**: docstrings, comentários, textos do OpenAPI e mensagens de commit em pt-BR; identificadores em inglês.
5. **Mudança de contrato** (código HTTP, campo removido ou renomeado) exige entrada `**BREAKING**` no CHANGELOG e guia de migração neste README.
6. **Diagramas** seguem a skill [`mermaid-design`](.claude/skills/mermaid-design/SKILL.md): parta de um modelo de `.claude/skills/mermaid-design/modelos/` e rode `pytest tests/docs -m "not e2e" --no-cov` (precisa de `npm ci` em `tests/docs` e do Chromium do Playwright) antes do push.

## 📄 Licença

MIT — veja [LICENSE](LICENSE).

## 👤 Autor

Rodrigo Quilez ([@rlquilez](https://github.com/rlquilez))

## 📚 Documentação adicional

- [CHANGELOG.md](CHANGELOG.md)
- [Métricas: configuração, catálogo e coleta](docs/METRICAS.md)
- [Arquitetura dos testes](tests/README.md)
- [Design system dos diagramas](.claude/skills/mermaid-design/SKILL.md)
- [Documentação FastAPI](https://fastapi.tiangolo.com/)
- [Exchange Calendars](https://github.com/gerrymanoim/exchange_calendars)
- [Redis Python Client](https://redis-py.readthedocs.io/)
- [Kong Gateway](https://docs.konghq.com/)
