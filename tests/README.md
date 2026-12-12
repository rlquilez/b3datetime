# 🧪 Arquitetura de testes do b3datetime

> Como a qualidade desta API é verificada, **por que** cada camada existe e **onde** cada uma roda no pipeline.
> Este documento é mantido junto com o código: toda mudança na suíte ou no `ci.yml` o atualiza.

## Sumário

- [Visão geral](#visão-geral)
- [A pirâmide, adaptada](#a-pirâmide-adaptada)
- [O pipeline, bloco a bloco](#o-pipeline-bloco-a-bloco)
- [Blocos](#blocos)
- [Tripwires: provar que o teste rodou](#tripwires-provar-que-o-teste-rodou)
- [Invariantes e o teste que trava cada uma](#invariantes-e-o-teste-que-trava-cada-uma)
- [Checklist: endpoint novo](#checklist-endpoint-novo)
- [Decisões](#decisões)
- [Números atuais](#números-atuais)
- [Como rodar localmente](#como-rodar-localmente)

## Visão geral

Cada bloco de teste é **um diretório** em `tests/` e **um job** no [`ci.yml`](../.github/workflows/ci.yml), com o nome no padrão `Bloco · ferramenta`. Todos rodam em **todo push na `main`** — não há `paths-ignore` nem bloco opcional — e a imagem só é publicada com **todos** aprovados (o `docker-publish` depende do `CI OK`, que agrega cada bloco).

| Diretório | Bloco | O que prova | Dependências |
|---|---|---|---|
| `tests/unit/` | **Unitários** | regras de cada peça isolada: serviços, calendário, cache, middleware, configuração, os scripts de gate | nenhuma — sem I/O, relógio injetado, `fakeredis`, calendário sintético |
| `tests/api/` | **Componente** | a aplicação ASGI inteira, em processo: cada endpoint, cada código documentado, contrato OpenAPI, proxy, CORS, estáticos | nenhuma — `httpx.ASGITransport`, sem lifespan |
| `tests/integration/` | **Integração** | o encontro com o mundo real: Redis real, calendário BVMF real, lifespan real, a app inteira com tudo real | Redis em `localhost:6379` (db 15) |
| `tests/property/` | **Property-based** | propriedades que valem para **toda** entrada gerada, não só para os exemplos escolhidos: nunca levanta, nunca vaza, é idempotente, preserva o resto | nenhuma — Hypothesis |
| `tests/architecture/` | **Arquitetura** | as regras de desenho: camadas e dependências entre módulos (import-linter), import sem I/O (audit hook) e as convenções do CLAUDE.md sobre a AST | nenhuma |
| `tests/docs/` | **Documentação · diagramas** | todo diagrama Mermaid dos `.md` (e os modelos da skill) **como o GitHub o desenha**, nos modos claro e escuro: design system, Agentic Mermaid, contraste e escala | Node ≥ 22 (`npm ci` em `tests/docs`) e o Chromium do Playwright |
| `tests/e2e/` | **E2E** | a **imagem Docker** publicável, caixa-preta: 100% das respostas documentadas, consultas de domínio, documentação, resiliência | Docker (4 ambientes de containers) |
| `tests/dast/` | **DAST** | a mesma imagem **sob ataque**: varredura ativa do OWASP ZAP em toda operação do contrato, nas páginas de documentação e nos assets JavaScript vendorizados | Docker (`tests/stack/compose.yaml` + ZAP) |
| `tests/load/` | **Performance** | a mesma imagem **sob carga concorrente**: todas as operações a taxa constante, o pior caso de `/v1/trading-days` em paralelo e o health medido durante os dois | Docker (`tests/stack/compose.yaml` + k6) |

## A pirâmide, adaptada

A pirâmide clássica (muitos unitários, poucos E2E) continua valendo na **quantidade**: 310 unitários contra 61 E2E. Mas cada camada aqui existe porque **enxerga algo que as de baixo não enxergam**, e cada uma pegou ao menos um defeito real que as outras deixavam passar.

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
    nodeSpacing: 20
    rankSpacing: 10
    padding: 18
    wrappingWidth: 600
    diagramPadding: 24
---
flowchart TB
    prod("`**Produção**
    pós-deploy`")
    img("`**Imagem**
    smoke · E2E · DAST · k6`")
    mut("`**Mutação**
    os testes percebem um defeito?`")
    real("`**Integração · property-based**
    Redis e calendário reais · Hypothesis`")
    comp("`**Componente**
    o app ASGI inteiro, em processo, nos 3 proxies`")
    unit("`**Unitários**
    cada peça isolada, sem I/O, relógio injetado, fakeredis`")
    est("`**Estática**
    lint · tipos · arquitetura · código morto · SAST · SCA · oasdiff`")

    prod ~~~ img ~~~ mut ~~~ real ~~~ comp ~~~ unit ~~~ est
    classDef dados fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class prod externo
    class img principal
    class mut dados
    class real,comp,unit servico
    class est gateway
```

| Camada | O que só ela viu |
|---|---|
| Estática | `get_settings()` aplicado em vez das settings da app (#60), visto pela regra de AST; código que só os testes chamavam (#64), pelo vulture |
| Unitários | a idade `0.0` e a string vazia lidas como "ausente" (o truthiness que virava 503) |
| Componente | o `/docs` em branco atrás do Kong com `strip_path: true`, enquanto a suíte estava verde |
| Integração | a semântica real do Redis (`""` ≠ `None`, `MGET` parcial) e os feriados reais da BVMF |
| Property-based | a senha vazando em `redis://:senha@/0` (#58), o `\d` Unicode do pydantic-core (#59) e a idade do cache errada na virada do horário de verão (#61) |
| Mutação | dezenas de defeitos que a suíte deixava passar (score de 81,5% antes): fronteiras (`<` × `<=`) e mensagens conferidas só por trecho (#65) |
| Imagem | o DOMPurify com 19 CVEs de XSS dentro do Swagger UI (#69), visto pelo DAST; o event loop bloqueado, pela sabotagem do k6 |
| Produção | o HSTS presente e desligado (`max-age=0`) na borda (#72) |

## O pipeline, bloco a bloco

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
    subgraph estatica["Estática · 14 jobs"]
        direction LR
        lint("`**Lint**
        ruff · actionlint
        hadolint · shellcheck`") ~~~ tipos("`**Tipagem**
        mypy strict
        src · scripts · tests`")
        arq("`**Arquitetura**
        import-linter
        regras de AST`") ~~~ morto("`**Código morto**
        vulture · deptry
        fixtures sem uso`")
        sast("`**SAST**
        bandit · CodeQL
        zizmor`") ~~~ sca("`**SCA**
        pip-audit · Trivy fs
        dependency-review`")
        seg("`**Segredos · contrato**
        gitleaks
        oasdiff`") ~~~ docs("`**Documentação**
        diagramas Mermaid
        no Chromium`")
    end
    subgraph processo["Testes em processo"]
        direction LR
        unit("`**Unitários**`")
        comp("`**Componente**`")
        integ("`**Integração**
        Redis e calendário reais`")
        prop("`**Property-based**
        Hypothesis · 500 exemplos`")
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
    class lint,tipos,arq,sast,sca,seg,docs,morto gateway
    class unit,comp,integ,prop servico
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

| Estágio | Por que nesta posição |
|---|---|
| ① Estática | Não executa nada da aplicação: é o mais barato e falha mais cedo. Roda em paralelo com ②, sem dependências. Inclui a documentação: os diagramas são renderizados e medidos aqui. |
| ② Em processo | Testes rápidos, sem container. Cada bloco publica a sua cobertura parcial e o seu `junit`. |
| ③ Consolidação | A cobertura só faz sentido somada: o gate de 90% é aplicado **uma vez**, sobre os blocos combinados. O Sonar consome o resultado. |
| ④ Imagem | Só se constrói e se testa a imagem depois de o código passar em processo — testar a imagem de um código que já falhou é desperdício. E2E, DAST e performance carregam o artefato do `docker-verify` e exercitam, em paralelo, exatamente os bits que passaram no smoke e no Trivy. |
| Gate e entrega | `CI OK` decide; `docker-publish` só roda com ele verde. `release` e `SBOM` vêm depois da publicação. |
| Produção | Só depois do pull automático do `latest` existe o que este estágio confere: a resposta depois do Kong e do Cloudflare. Fica fora do `CI OK` — não há mais o que impedir; reprovar aqui é um alarme sobre a produção. |

## Blocos

### Análise estática

Não executa a aplicação; por isso roda primeiro e em paralelo.

| Job | O que verifica | Por que importa aqui |
|---|---|---|
| Lint · ruff | pyflakes, pycodestyle, bugbear, bandit (`S`), pylint (`PL`), complexidade (mccabe ≤ 10), FastAPI (`FAST`), código comentado (`ERA`), argumentos mortos (`ARG`), `except` cego (`BLE`), `banned-api` | `FAST001` é a mesma regra do Sonar `S8409`; o `banned-api` impede `datetime.now()`/`date.today()` fora de `get_current_datetime()`, que aplica o fuso das settings |
| Lint · infra | actionlint (workflows e o shell de cada `run:`), hadolint (todo `Dockerfile`, limiar `info`), shellcheck (`scripts/*.sh`) | o pipeline e a imagem também são código |
| Tipagem · mypy | `strict` + plugin do pydantic, em `src/`, `scripts/` **e** `tests/` | um teste mal tipado pode estar testando a coisa errada; dublês passam por `as_redis()` (um `cast` documentado), nunca por `# type: ignore` |
| SAST · bandit | padrões inseguros em `src/` (severidade média ou mais reprova) | o motor clássico de Python, com SARIF no code scanning |
| SAST · CodeQL | análise de fluxo de dados em Python e **nos workflows** (`actions`), suíte `security-extended` | o pipeline publica em produção: injeção num `run:` seria execução de código com os secrets do registry |
| SAST · zizmor | auditoria dedicada de GitHub Actions: injeção de template, permissões excessivas, `persist-credentials`, pin por SHA, cache envenenável, gatilhos perigosos, actions com vulnerabilidade conhecida | limpo até no perfil `pedantic`; o que só o perfil `auditor` aponta (secrets fora de *environment*) exigiria configuração no repositório e está registrado como decisão |
| Segredos · gitleaks | o histórico **inteiro** do git | um segredo removido do código continua no histórico |
| SCA · pip-audit / Trivy fs / dependency-review | CVEs nas dependências pinadas, no filesystem (inclui misconfig do `Dockerfile`) e nas dependências que um PR introduz | `CRITICAL`/`HIGH` reprovam |
| Documentação · diagramas | todo bloco ```` ```mermaid ```` dos `.md` rastreados e os modelos da skill: design system no código-fonte, `am verify` do Agentic Mermaid e o render no Chromium com o mermaid.js do GitHub | o README é a porta de entrada do projeto; um diagrama ilegível no modo escuro ou encolhido a 7 px passava em toda revisão de código (ver [Diagramas](#diagramas--testsdocs)) |
| Contrato · oasdiff | `tests/contract/openapi.json` contra o snapshot da última release | breaking change no contrato só passa com bump de MAJOR — e como todo push vai para produção, a quebra e o bump chegam juntos |

**O contrato é um artefato versionado.** `tests/contract/openapi.json` é o `/openapi.json` que a API serve atrás do Kong, gerado em processo por `scripts/gerar_openapi.py`. Um teste do bloco de componente exige que ele esteja em dia: mudar o contrato sem regenerar reprova, e regenerar faz a mudança aparecer no diff do commit. A sabotagem de referência — remover o campo obrigatório `close` de `/v1/hours` — é barrada pelo oasdiff como `response-required-property-removed`.

**Semgrep foi avaliado e não adotado:** seria o quarto motor de SAST para Python, ao lado de CodeQL `security-extended`, Sonar e bandit (mais as regras `S` do ruff), com custo de triagem e sem regra exclusiva relevante para este código.

### Arquitetura — `tests/architecture/` + `[tool.importlinter]`

O desenho da aplicação, verificado em vez de descrito. Duas camadas:

**Contratos de dependência** (import-linter, `lint-imports`), sobre o grafo de imports:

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
    entry("`**Entrada do pacote**
    python -m b3datetime`")
    main("`**main**
    composição: lifespan, handlers`")
    routers("`**routers**
    hours · dates · health · root`")
    deps("`**dependencies**`")
    services("`**services**
    redis_service · calendar_service`")
    config("`**config**`")
    mw("`**middleware**`")
    static("`**static**`")
    ex("`**openapi_examples**`")

    entry --> main --> routers --> deps --> services --> config
    main -.-> mw
    main -.-> static
    routers -.-> ex
    classDef dados fill:#FFFAF4,stroke:#E6CEB1,stroke-width:1.5px,color:#8B623C
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef externo fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#64748B
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    classDef servico fill:#FFFFFF,stroke:#B9DCD1,stroke-width:1.5px,color:#356C60
    class entry entrada
    class main principal
    class routers,deps,services servico
    class config dados
    class mw,static,ex externo
```

| Contrato | Regra |
|---|---|
| camadas | `__main__` > `main` > `routers` > `dependencies` > `services` > `config` — só se importa para baixo |
| routers independentes | `hours`, `dates`, `health`, `root` e `metrics` não se importam entre si |
| domínio sem web | `services` e `config` não importam `fastapi`, `starlette` nem `uvicorn` |
| confinamento | `redis` só em `redis_service`; `exchange_calendars`/`pandas` só em `calendar_service`; `uvicorn` só em `__main__`; `prometheus_client` só em `metrics` (registry por app, rótulos limitados num lugar só) |
| folhas | `middleware`, `static`, `openapi_examples`, `metrics` e `config` não importam nada do pacote |
| sem ciclos | entre módulos irmãos de `b3datetime`, `routers` e `services` |

**Regras que o grafo de imports não alcança** (pytest, `tests/architecture/`):

- `test_import_sem_io.py` — o `import b3datetime.main` roda num subprocesso com `sys.addaudithook`, num diretório com um `.env` plantado: nenhum socket, nenhum subprocesso, nenhum arquivo lido no diretório de trabalho. Prova a invariante "nada faz I/O no import" sem depender de cronômetro. Um segundo teste trava os imports preguiçosos (PEP 810, #118): depois de `import b3datetime.main` e `create_app()`, nem `exchange_calendars`, nem pandas, nem numpy, nem redis estão em `sys.modules` (eram ~390 ms e ~600 módulos que só o `lifespan` usa);
- `test_convencoes.py` — sobre a AST: nada instancia `Settings`/`create_app` em nível de módulo; nenhum `Depends(get_settings)`; `RedisService` e `build_bvmf_calendar` só são construídos no `lifespan`; modelos de resposta só no router que os declara; todo router está publicado.

Sabotagens de referência: um `import fastapi` em `services` quebra o contrato "domínio sem web"; um `get_settings()` em nível de módulo faz o audit hook apontar a leitura do `.env`; tirar o `__lazy_modules__` do `calendar_service.py` faz o teste dos imports pesados listar `exchange_calendars`, `numpy` e `pandas`.

### Código morto — `tests/dead_code/`

Código que ninguém chama ainda é lido, revisado, mantido e — no caso deste projeto — mutado e coberto. O bloco procura três tipos:

| Ferramenta | O que acha | Configuração |
|---|---|---|
| vulture | funções, classes e atributos sem uso em `src/` (confiança ≥ 60) | `[tool.vulture]`; handlers registrados por decorador são ignorados; `tests/dead_code/vulture_whitelist.py` lista, com o motivo, o que o framework usa e a análise estática não vê (campos Pydantic preenchidos por keyword, a factory chamada pelo nome no `--factory`) |
| deptry | dependência declarada e não usada, usada e não declarada, ou só transitiva | `tests/dead_code/deptry.toml` (fora do `pyproject.toml`: com `[project]` presente, o deptry ignoraria os `requirements*.txt`) |
| pytest-deadfixtures | fixtures que nenhum teste pede | coleta inclusive o E2E (`-m "e2e or not e2e"`), senão as fixtures dele pareceriam órfãs |

O código comentado (o código morto que sobrevive como comentário) é pego pelo ruff (`ERA`).

**O que o bloco removeu ao nascer** (#64): `TradingCalendar._sessions`, um atributo nunca lido que segurava o `DatetimeIndex` inteiro da janela de 10 anos em memória; `RedisCache.get`, `RedisCache.clear` e `RedisService.timezone`, API que só os testes chamavam; a fixture `today_session`; e o literal `favicon.png` duplicado em `main.py` (agora a constante `FAVICON`). As constantes de versão dos assets vendorizados ganharam um teste que as confere contra os próprios arquivos — eram o único registro de versão de bibliotecas JS que nem o Dependabot nem o Trivy enxergam.

### Diagramas — `tests/docs/`

Os diagramas são documentação que o leitor **vê**, e o que ele vê depende de um renderizador que não está neste repositório: o iframe do GitHub, com o mermaid.js da versão dele, o `initialize` dele e um fundo `#0d1117` no modo escuro que nenhuma revisão de código enxerga. O bloco reproduz esse renderizador e mede o resultado. O design system que ele impõe — e o porquê de cada regra — está na skill [`mermaid-design`](../.claude/skills/mermaid-design/SKILL.md).

| Camada | Onde | O que reprova |
|---|---|---|
| Design system no código-fonte | `test_estilo.py` (roda sempre, sem Node) | frontmatter diferente do canônico da família (`tests/docs/design.py`), cor fora da paleta, `%%{init}%%`, tag além de `<br>`, emoji, linha de rótulo com mais de 64 caracteres, `__` em markdown string, `linkStyle`, sequência sem o painel ou com `autonumber`, transição de estado que quebra linha |
| Agentic Mermaid | `test_agentic.py` (`am verify`, canal local) | erro de nível 1 (`RENDER_FAILED`, `GROUP_BREACH`…) e todo aviso fora dos tolerados, inclusive `LABEL_OVERFLOW` e `LOW_CONTRAST`; e um layout vazio — com markdown strings o `am` marca o fluxograma como opaco e "passa" sem modelar nada, por isso o diagrama é convertido antes (`tests/docs/agentic.py`) |
| Render fiel ao GitHub | `test_render.py` + `renderizador.py` (Chromium) | erro de render, rótulo cortado ou fora da forma, tag visível, nós sobrepostos, **texto abaixo de 4,5:1 contra a superfície realmente pintada** (`elementsFromPoint`, com transparências compostas), linha abaixo de 3:1 contra o fundo, **corpo efetivo abaixo de 14 px** depois de o GitHub encolher o SVG até caber na coluna — 838 px no README da página inicial, 1012 px nos demais `.md` (as larguras reais do iframe, medidas no github.com) |

`diagramas.py` extrai os blocos de todo `.md` que o `git ls-files` lista: um arquivo novo com diagrama entra na verificação sozinho, sem lista para manter. As duas camadas que precisam de Node e Chromium têm o marcador `diagramas`, fora da execução padrão como o `e2e`; o job roda `pytest tests/docs -m "not e2e"` e publica as capturas (claro e escuro de cada diagrama) como artefato `diagramas`.

**Visto reprovando:** contra os 13 diagramas anteriores ao redesenho (#79–#83), 62 falhas — os 13 com frontmatter fora do padrão, `<i>` e emoji, oito encolhidos a 6,6–11 px efetivos e textos a 2,x:1 no modo escuro (`#cccccc` sobre `#585858`).

### Unitários — `tests/unit/`

Sem I/O. Duas armadilhas moldaram o desenho das fixtures (`tests/conftest.py`):

- **Relógio injetado, não remendado.** O `RedisCache` captura a função de tempo na construção; um `monkeypatch` em `get_current_datetime` passaria batido. O `FakeClock` é passado como `now_fn`.
- **`Settings(_env_file=None)` em toda fixture**, para um `.env` local não mudar o resultado.

Inclui a **tabela-verdade completa** do estado do health (64 combinações, `test_health_evaluate.py`), a validação de período chamada direto (`test_validate_range.py`), o oráculo do calendário da B3 (`test_calendario_b3.py`) e os scripts de gate do CI (`test_scripts_*.py`).

**Métricas** (`test_metrics.py`, `test_redis_stats.py`): regras do token, rótulos (template de rota, `<unmatched>`, `OTHER`), o middleware (status, `500` em exceção, requisições em andamento) e os contadores do `RedisService`, com contagens exatas. O formato exposto é **contrato com o coletor externo**: `tests/contract/metricas.txt` é o snapshot de uma exposição de referência (nomes, tipos, ajudas, rótulos e baldes), e o catálogo de `docs/METRICAS.md` precisa listar exatamente as séries `b3datetime_*`. Uma série nova sem documentação reprova. Para regravar o snapshot depois de uma mudança deliberada: `PYTHONPATH=src:. python tests/unit/test_metrics.py`.

### Componente — `tests/api/`

A aplicação real montada por `build_app` (`tests/conftest.py`), com `fakeredis` e o calendário sintético em `app.state`, chamada por `httpx.ASGITransport` — sem lifespan, sem rede.

- **Três formas de proxy** pela fixture `proxy_mode`: sem proxy, Kong com `strip_path: true` e com `strip_path: false`. Foi a ausência dela que deixou o `/docs` quebrar em produção com a suíte verde.
- **Contrato OpenAPI derivado das rotas** (`test_openapi.py`): rota nova sem documentação, ou sem linha em `DOCUMENTED_CODES`, reprova.
- **"Hoje" é o de São Paulo**: entre 00:00 e 03:00 UTC a data UTC já virou e a de SP não (`test_dates.py`).
- **`/metrics` de ponta a ponta** (`test_metrics.py`): desligado é `404` idêntico a rota inexistente (nem com header aparece); `401` com o desafio Bearer e `no-store`; o formato negociado; cada requisição contada pelo template da rota (os assets como `/static`); o estado do Redis, do cache e do calendário; e as três formas de proxy.

### Integração — `tests/integration/`

Onde a suíte encontra o mundo real, ainda em processo (a falha aponta a linha e a cobertura conta):

| Arquivo | O que é real |
|---|---|
| `test_redis_contract.py` | a semântica do Redis da qual as correções dependem (`""` ≠ `None`, `decode_responses`, `MGET` parcial) — a defesa contra drift do `fakeredis` |
| `test_calendario_bvmf.py` | o `exchange_calendars` real, de 2017 a 2025: nenhum pregão nos fechamentos da B3, contagem anual plausível, Quarta de Cinzas aberta |
| `test_lifespan.py` | o lifespan real, a app subindo com calendário quebrado e com Redis fora, e o import sem I/O |
| `test_app_real.py` | a app inteira com Redis real, calendário real e lifespan real, inclusive o `/metrics` com os coletores do processo registrados no arranque |

O calendário real é sempre construído com `start`/`end` explícitos: a janela de produção anda todo dia, e um teste preso a ela apodreceria.

### Property-based — `tests/property/`

Testes por exemplo verificam os casos que alguém lembrou de escrever. Testes por propriedade descrevem o que tem de valer para **qualquer** entrada e deixam o [Hypothesis](https://hypothesis.readthedocs.io/) procurar o contraexemplo — e, quando acha, encolhê-lo até o menor caso que ainda falha.

| Perfil (`HYPOTHESIS_PROFILE`) | Exemplos | Uso |
|---|---|---|
| `dev` (padrão) | 100 | ciclo local |
| `ci` | 500, sem `deadline`, `print_blob` | o job do CI, com `--hypothesis-seed=$GITHUB_RUN_ID`: um re-run reproduz o resultado, cada push explora entradas novas |
| `mutation` | 25, determinístico, sem banco | o teste de mutação: o mesmo mutante é julgado sempre da mesma forma |

**O primeiro bloco já pagou o investimento.** Escrito antes da correção, `test_redact_url.py` reprovou quatro das cinco propriedades da redação da URL do Redis (#58): a função levantava com porta inválida — derrubando o lifespan, que loga a URL — e devolvia **inteiras, com a senha**, as URLs sem host (`redis://:senha@/0`) e com credencial na query (`?password=`). Os doze exemplos que a suíte tinha passavam todos.

| Arquivo | Propriedades |
|---|---|
| `test_redact_url.py` | nunca levanta, nunca vaza (userinfo com e sem host, query), preserva o resto, idempotente |
| `test_horarios.py` | aceito ⇔ `HH:MM` ASCII; `_as_str` identidade/inverso; bytes inválidos → 502 |
| `test_calendario.py` | sessões ⊔ não-sessões = intervalo; `is_session` ⇔ `sessions_in_range`; oráculo de `_validate_range`; Páscoa = `dateutil.easter` |
| `test_middleware.py` | o caminho sempre começa com o prefixo; idempotência; `raw_path` acompanha `path` |
| `test_token_metricas.py` | o token certo autoriza com `Bearer` em qualquer caixa; outro token, prefixo ou extensão dele nunca; nenhum header levanta |
| `test_api_schemathesis.py` | **fuzzing da API inteira pelo contrato** (Schemathesis): para cada operação, requisições válidas e inválidas geradas do OpenAPI; nenhum 5xx, status/content-type/schema conformes, entrada inválida → 4xx, método não suportado → 405 com `Allow` |
| `test_cache_estado.py` | **máquina de estados** (`RuleBasedStateMachine`): idade = tempo real em qualquer fuso; `0.0` ≠ ausente; expirado ⇔ idade > TTL |

O Schemathesis roda em processo sobre a app real, com só o lifespan trocado por um que injeta os dublês. Num run do perfil `ci`, só `/v1/trading-days` recebe ~540 requisições geradas (≈ 165 × `200`, 230 × `400`, 140 × `422`), e toda operação é chamada também com métodos não suportados. A aceitação de dado "positivo" fica desligada em `trading-days`, que responde `400` documentado a períodos válidos pelo schema mas inválidos pelo domínio — regra provada à parte pelo oráculo de `_validate_range`. Marcado `api_fuzz`, fica fora da mutação.

**Uma propriedade só vale o que a estratégia explora.** A primeira versão da máquina de estados sorteava fuso e instante ao acaso e **não pegou** a sabotagem "idade em relógio de parede" (o bug B3, #61): quase nenhuma sequência atravessava uma virada de horário de verão. A versão final começa perto de viradas **reais**, calculadas do tzdata (127, em 6 fusos), e reprova a sabotagem.

`test_horarios.py` trava o padrão `HH:MM`: aceito **se e somente se** está entre os 1440 horários ASCII — gerando quase-horários com dígitos arábico-índicos, devanágari e de largura total, que o `\d` Unicode do pydantic-core deixava passar (#59). Também prova que `_as_str` é a identidade sobre `str`, o inverso de `encode` sobre UTF-8, e que qualquer byte inválido vira o 502 documentado, nunca um 500.

### Mutação — `[tool.mutmut]` + `scripts/mutation_gate.py`

Cobertura diz que uma linha **rodou**; mutação diz se algum teste **perceberia** se ela estivesse errada. O [mutmut](https://github.com/boxed/mutmut) gera centenas de variações do código — `>` vira `>=`, `or` vira `and`, uma string vira `"XX…XX"`, um argumento some — e roda a suíte contra cada uma. Mutante que sobrevive é um defeito que a suíte deixaria passar.

| | Antes (#65) | Depois |
|---|---|---|
| Mutantes | 644 | 733 |
| Mortos | 525 | 730 |
| Sobreviventes | 119 | 3 (equivalentes documentados) |
| **Score** | **81,5%** | **99,59%** |

O job **Mutação · mutmut** é bloqueante: o score (`detectados / avaliados`) não pode ficar abaixo de `[tool.b3datetime.quality] mutation_min_score` (99%, e só sobe). O gate também reprova um run que não avaliou ou não detectou mutante nenhum — o sintoma de uma configuração quebrada.

O que tornou o resultado confiável:

- **o pacote precisou mudar de nome.** O mutmut 3 recusa um pacote chamado `src` (`assert not name.startswith("src.")`); daí o layout `src/b3datetime/` (#52);
- **`--no-cov` na execução da mutação.** Com a cobertura ligada, cada execução parcial reprovaria no `fail_under` e *todo* mutante contaria como morto — um 100% falso;
- **o mutmut não muta funções decoradas.** A lógica dos handlers (`@router.get`) foi extraída para funções comuns (`_dias_do_periodo`, `_montar_health`, `_metadados`…), que a mutação alcança;
- **perfil `mutation` do Hypothesis**, determinístico: o mesmo mutante é julgado sempre do mesmo jeito;
- **fora da seleção, para o veredito depender só do comportamento:** o E2E (imagem); o fuzzing da API inteira (`api_fuzz`, exercita todas as rotas a cada exemplo); a arquitetura (lê o código-fonte, que no diretório da mutação tem os trampolins do mutmut); os testes com asserção de tempo (marcador `tempo`), que estouram com vários processos em paralelo; e a **integração**, porque os processos paralelos dividem o mesmo Redis (db 15) e o `flushdb` de um apagava os dados do outro. Esses dois últimos produziram "mortes" aleatórias — o mesmo mutante morria no Mac e sobrevivia no CI. O que a integração exercitava em `src/` ganhou teste determinístico (o lifespan com dublês, o início da janela móvel com um `exchange_calendars` falso), e dois runs seguidos dão exatamente o mesmo resultado.

Os 3 sobreviventes de #66 eram equivalentes, mantidos de propósito: `allow_credentials=False` explícito no CORS (é o default do Starlette; trocar por `None` ou omitir dá no mesmo) e `redirect_slashes=False` trocado por `None` (também falso). Na v2.2.0 sobra só o último.

**O `/metrics` (#107) entrou com 36 sobreviventes, e nenhum ficou.** Os equivalentes desapareceram simplificando o código: o `"surrogatepass"` de um `encode` que nunca vê surrogate, o `detail="Not Found"` que o Starlette já usa, o `auto_describe` que só importa com registro duplicado, o `accept or ""` e os nomes de header, que viraram constantes de módulo. Os demais pediam teste: o `# UNIT` do OpenMetrics, o registry do `ProcessCollector` (que no macOS não emite nada) e contadores que chegam a 2, para matar o `+= 1` → `= 1`. Um deles dependia da máquina: `tzinfo=None` sobrevivia num Mac no fuso de São Paulo, o mesmo das settings, e morreria no runner em UTC. O teste agora usa Tóquio, que não é o fuso de nenhum ambiente.

**Como os 117 sobreviventes foram tratados.** Cada um foi lido. A maioria revelou testes que só conferiam *trechos* de mensagem — `tests/api/test_respostas_exatas.py` passou a conferir o envelope de erro inteiro — e fronteiras sem teste (idade do cache **igual** ao TTL, reconexão **exatamente** no intervalo). Outros mostraram lógica presa em handlers ou código redundante (um fallback de cobertura que o `TradingCalendar` já fazia, um `setdefault` defensivo), que foi removido. Os **equivalentes** — mudanças que não alteram comportamento observável, como `"utf-8"` → `"UTF-8"` — recebem `# pragma: no mutate` **com a justificativa na mesma linha** (o pragma do mutmut só vale em linha de *statement*, por isso algumas expressões foram reescritas numa linha só). `_example`, que monta os exemplos do health **no import**, fica inteira fora (`no mutate block`): o mutmut ativa o mutante depois do import, e quem verifica o que ela produz é o snapshot do contrato.

### E2E — `tests/e2e/`

Contra a **imagem real**, em quatro ambientes (`principal`, `sem_redis`, `sem_calendario`, `redis_tardio`). Cada par (operação, código) do `/openapi.json` servido tem um caso, e um teste exige que o conjunto coberto seja **igual** ao documentado. As regras do calendário da B3 que servem de oráculo vivem em `tests/e2e/calendario_b3.py` — importáveis sem arrastar o marcador `e2e`, e testadas por si só no bloco unitário.

Roda contra **os bits exatos** que passaram no smoke e no Trivy: o `docker-verify` exporta a imagem como artefato e o E2E a carrega. Inclui `test_exemplos_do_readme.py`, que **executa cada exemplo do README** — os `curl` e os programas Python — trocando só a URL pública pela do ambiente: a documentação não pode mentir sobre como usar a API.

Com `E2E_BASE_URL`, a mesma suíte roda contra uma API já no ar, só com o que lê.

O `/metrics` fica fora do contrato e, portanto, fora da cobertura de 100% acima. Quem o cobre é `test_metricas.py`: o ambiente `principal` sobe com um `METRICS_TOKEN` novo a cada execução, e o teste confere o `401`, a coleta com o token (as séries `process_*`, que só existem no Linux da imagem, e o `build_info` igual ao de `GET /`), o OpenMetrics negociado, o `404` nos ambientes sem token e o log do arranque, que anuncia o estado e nunca traz o token. Contra a produção, vale só a garantia negativa: sem o token, nunca `200`.

**A documentação é aberta num navegador real** (`test_documentacao_no_navegador.py`, Playwright e Chromium headless). Duas vezes o `/docs` ficou em branco em produção com a suíte verde:

1. os assets davam 404 atrás do Kong;
2. a CSP do Cloudflare bloqueou o script inline do Swagger UI e os estilos do ReDoc (#75).

Conferir que página e assets respondem 200 não pegava nenhum dos dois. Agora o teste abre `/docs` e `/redoc` e exige:

- o título e **toda operação do contrato** visíveis (no ReDoc 3, que mostra uma tag por vez em rotas `#/<tag>/<operationId>`, cada operação é aberta pelo menu lateral);
- o *Try it out* executando de fato um `GET /v1/hours` pela página, e a busca do ReDoc devolvendo resultado;
- nenhum erro de JavaScript, de console ou de CSP.

As exceções aceitas são duas, ambas bloqueios desejados: o logo do ReDoc, que vem de `cdn.redoc.ly` (`logo-mini-full.svg` no 3.x), e o beacon do Cloudflare Web Analytics.

Contra a imagem, a **CSP da borda é injetada** em toda resposta, para a documentação sobreviver a ela antes de ser publicada. Contra a produção (pós-deploy), valem os headers reais. Visto reprovando: contra a imagem anterior à correção, o `/docs` não renderiza e o `/redoc` acusa o worker `blob:` bloqueado. Na troca para o ReDoc 3 (#111), o teste antigo reprovou porque as operações deixaram de estar todas numa página só; a versão nova abre cada uma pela rota dela. O Playwright fica em `requirements-browser.txt`, fora do `requirements-dev.txt`, porque só os jobs que abrem navegador precisam dele (e de um Chromium baixado à parte); sem ele, o módulo é pulado (`importorskip`), e no CI o job de E2E reprova qualquer pulo.

### DAST — `tests/dast/`

SAST e SCA leem código e manifestos; o DAST **ataca a aplicação rodando**. É o único bloco que enxerga três coisas:

- os **assets JavaScript vendorizados** (`src/b3datetime/static/assets/`: Swagger UI e ReDoc). Nenhum gerenciador os instala, então o Trivy não sabe que existem. O Dependabot só sabe pelo manifesto `tests/assets_vendorizados/package.json`, criado para ele avisar de versão nova (#111). Como o ZAP não reconhece todo formato de versão (não viu o `n.version="3.4.13"` minificado do ReDoc 2.5.4), `api/test_static.py` fixa o DOMPurify embutido em cada bundle;
- o comportamento HTTP da imagem diante de entrada hostil: injeção, *path traversal*, divulgação de informação, respostas de erro;
- os headers de segurança das respostas.

**Já pagou o investimento na primeira varredura.** O Swagger UI 5.17.14 servido em `/docs` embutia o **DOMPurify 3.1.4**, com 19 CVEs de XSS conhecidos. O ZAP o apontou pela regra 10003 (*Vulnerable JS Library*, base do retire.js), e os assets foram atualizados para Swagger UI 5.33.0 e ReDoc 2.5.4 (#69). Pagou de novo em #105: o ZAP 2.17.1 trouxe assinaturas novas e reprovou o próprio PR de atualização (#100), por causa do DOMPurify 3.4.13 do Swagger UI 5.33.0. O Swagger UI foi para 5.36.0 (DOMPurify 3.4.17), sem nenhum filtro novo no plano.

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
    nodeSpacing: 40
    rankSpacing: 30
    padding: 18
    wrappingWidth: 400
    diagramPadding: 24
---
flowchart LR
    stack("`**tests/stack**
    a imagem verificada
    + Redis semeado`")
    subgraph plano["tests/dast/plano-imagem.yaml"]
        direction TB
        filtros("`**alertFilter**
        justificados, escopo mínimo`")
        oa("`**openapi**
        o contrato servido`")
        sp("`**spider**
        /docs e /redoc`")
        ps("`**Varredura passiva**`")
        ativa("`**Varredura ativa**`")
        rel("`**Relatórios**
        HTML · JSON
        árvore de sites`")
        filtros --> oa --> sp --> ps --> ativa --> rel
    end
    exit(["`**exitStatus**
    Low ou acima reprova`"])
    trip(["`**dast_resumo.py**
    toda operação com 2xx`"])

    stack --> plano
    plano --> exit
    plano --> trip
    classDef gate fill:#FFFFFF,stroke:#334155,stroke-width:2px,color:#334155
    classDef gateway fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    class stack principal
    class filtros,oa,sp,ps,ativa,rel gateway
    class exit,trip gate
    style plano fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
```

| Peça | Papel |
|---|---|
| `tests/dast/Dockerfile` | fixa o ZAP por versão **e digest**; o Dependabot (`docker`, `/tests/dast`) propõe os novos |
| `tests/dast/plano-imagem.yaml` | o plano do Automation Framework, com cada decisão comentada |
| `tests/stack/compose.yaml` | o alvo: a imagem verificada, Redis semeado (`10:00`/`17:00`) e `ROOT_PATH=/b3datetime`, o formato que o Kong entrega |
| `scripts/dast_resumo.py` | o tripwire de cobertura, um veredito por risco independente do ZAP e o resumo do job |

**Filtros: só com justificativa e com o menor escopo possível.** Um alerta novo, de qualquer outra regra ou URL, reprova o job.

| Regra | Tratamento | Por quê |
|---|---|---|
| 10038 CSP · 10020 anti-clickjacking · 10021 `nosniff` | rebaixadas a **Info**: continuam no relatório | os headers de segurança são da **borda** (Cloudflare), por decisão de projeto; um dono só evita headers duplicados ou divergentes. A presença deles em produção é verificada pelo job de pós-deploy |
| 10096 *Timestamp Disclosure* | falso positivo, só em `/static/*.js` | são constantes de 10 dígitos do JavaScript minificado, não timestamps do servidor |
| 2 *Private IP Disclosure* | falso positivo, só em `redoc.standalone.js` | o gerador de exemplos do ReDoc devolve o literal `192.168.0.1` para campos `format: ipv4` |

**Uma varredura vale o que ela alcança.** Na primeira versão, o ZAP importava `/v1/trading-days` do OpenAPI com o próprio nome do parâmetro como valor (`start=start&end=end`). Toda requisição, inclusive as de ataque, morria no `422` da validação, e a lógica do endpoint nunca era exercitada, sem alerta nenhum. Por isso:

- os parâmetros `start`/`end` ganharam **exemplos no contrato** (2026-09-01 a 2026-09-07). Esse é exatamente o período cujas respostas são os dois exemplos de `200` já documentados, e `tests/integration/test_calendario_bvmf.py` trava o par. O *Try it out* do `/docs` também ganhou com isso;
- o tripwire exige que **toda operação do contrato** apareça na árvore de sites do ZAP **com resposta 2xx**. Hoje: 8 de 8.

**Sem SARIF no code scanning, de propósito.** Os alertas informativos de header virariam alertas abertos permanentes na aba Security. O relatório HTML/JSON fica no artefato `dast-report`, e a tabela de alertas vai para o resumo do job.

**Ativo só no CI.** A varredura ativa envia milhares de requisições hostis, então só roda contra o container efêmero do job, nunca contra produção. Em produção, o pós-deploy faz apenas uma checagem passiva.

Sabotagem de referência: com os filtros movidos para depois da varredura, eles não se aplicam aos alertas já levantados, e o `exitStatus` reprova (`An alert has been raised with a risk of at least: Low`). Com os assets antigos, a 10003 reprova.

### Performance — `tests/load/`

O teste de escala em processo (`tests/unit/test_calendar_service.py::test_custo_do_complemento_nao_escala_com_o_numero_de_sessoes`) prova que `/v1/trading-days` não voltou a ser quadrático, mas mede uma chamada por vez, sem servidor. Uma classe de regressão só aparece com **várias requisições simultâneas** contra o servidor real, de um único worker do uvicorn:

- uma chamada **bloqueante** dentro de um handler `async` (I/O síncrono, `time.sleep`, CPU pesado) congela o event loop — e com ele o `/v1/health` que o orquestrador consulta;
- 5xx ou conexão recusada sob concorrência;
- vazão abaixo do mínimo.

O [k6](https://grafana.com/docs/k6/) roda `tests/load/smoke.js` contra a imagem verificada, na rede de `tests/stack/compose.yaml`:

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
flowchart LR
    subgraph setup["setup()"]
        direction TB
        info("`**Janela**
        /v1/calendar-info`") --> ocioso("`**Health ocioso**
        50 vezes em série, p95`")
    end
    subgraph carga["30 s de carga simultânea"]
        direction LR
        mix("`**mix**
        todas as operações · 10 it/s`")
        caro("`**caro**
        trading-days, span máximo · 5/s`")
        health("`**health sob carga**
        10/s`")
    end
    lim(["`**Limiares do k6**
    thresholds por cenário`"])
    trip(["`**k6_resumo.py**
    amostras em todo endpoint`"])

    setup --> carga
    carga --> lim
    carga --> trip
    classDef entrada fill:#FFFFFF,stroke:#DCE4EC,stroke-width:1.5px,color:#334155
    classDef gate fill:#FFFFFF,stroke:#334155,stroke-width:2px,color:#334155
    classDef principal fill:#E8F7F2,stroke:#0F9F87,stroke-width:2.5px,color:#075E50
    class info,ocioso entrada
    class mix,caro,health principal
    class lim,trip gate
    style setup fill:#F8FAFD,stroke:#B9CBDF,stroke-width:1.5px,color:#344C68
    style carga fill:#F8FCFA,stroke:#C8E5DA,stroke-width:1.5px,color:#257361
```

| Limiar | Valor | O que pega |
|---|---|---|
| `http_req_failed` | `== 0` | qualquer erro HTTP ou de conexão |
| `checks` | `== 100%` | status diferente de `200` ou corpo que não é JSON |
| `dropped_iterations` | `== 0` | a taxa constante não foi sustentada |
| p95 por endpoint | `< 250 ms` (caro: `< 750 ms`) | regressão grosseira de latência; localmente todos respondem em 1–14 ms |
| health sob carga | p95 `< 5×` o ocioso do mesmo run, com piso de 10 ms | event loop bloqueado. Ser **relativo** tolera um runner lento, mas não um loop parado |

**Visto reprovando.** Uma imagem sabotada com `time.sleep(0.1)` no cálculo do período cruza 10 limiares: health 217× o ocioso, p95 de 1,2 a 2,2 s e 155 iterações descartadas (exit 99). A imagem real sustenta ~97 req/s com p95 ≤ 14 ms e health sob carga a 1,4× o ocioso.

**A suspeita que não se confirmou.** O plano previa que `get_trading_days` (`async def`, com CPU no event loop) degradaria o health e teria de virar `def`, rodando no threadpool. Medido, o pior caso (span máximo com `exclude=true`) custa 3–8 ms e o health sob carga fica em 1,4× o ocioso. Não houve mudança, e o próprio k6 é o alarme se isso mudar.

**Tripwires.**
- `scripts/k6_resumo.py` exige **amostras** em todo endpoint. Um limiar de p95 sobre um endpoint que nunca foi chamado passa em silêncio, porque o p95 de nada é zero.
- O script também reprova qualquer limiar cruzado, de forma independente.
- `tests/unit/test_scripts_k6_resumo.py` exige que o `ENDPOINTS` do script cubra exatamente as operações do contrato: um endpoint novo sem cenário de carga reprova antes do CI.

O k6 (2.4.0) fica fixado por digest em `tests/load/Dockerfile`, no mesmo padrão do ZAP, com Dependabot em `/tests/load`. Os actions `grafana/setup-k6-action` e `run-k6-action` seriam dois actions a mais para pinar e auditar. O script fica fora do Sonar (`sonar.test.exclusions`): é JavaScript do runtime do k6, com globais como `__ENV`, e quem o valida é o próprio k6 a cada run.

### Produção — pós-deploy

A produção puxa o `latest` sozinha, num mecanismo fora deste repositório. O job **Produção · pós-deploy** confere, de fora e sem nenhum secret, o que só existe depois disso:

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
    participant CI as Pós-deploy
    participant CF as Cloudflare + Kong
    participant API as b3datetime em produção
    rect rgb(248, 250, 252)
    CI->>CF: GET /b3datetime/ a cada 15 s
    CF->>API: GET /
    API-->>CI: build do commit em execução
    Note over CI: segue quando build = GITHUB_SHA
    CI->>CF: E2E de leitura
    CF-->>CI: contrato, consultas, documentação
    CI->>CF: ZAP passivo
    CF-->>CI: respostas como o cliente as recebe
    Note over CI: 8 de 8 operações com 2xx
    CI->>CF: GET /, /v1/health, /docs, /redoc
    CF-->>CI: headers de segurança da borda
    Note over CI: valores conferidos, nenhum repetido
    end
```

| Passo | O que pega |
|---|---|
| Aguardar `build == GITHUB_SHA` | o pull automático parou, e a imagem nova nunca chegou |
| E2E em modo URL | contrato, consultas e documentação quebrados **depois** do Kong e do Cloudflare (prefixo, `strip_path`, assets) — inclusive a documentação **renderizada no Chromium** sob a CSP real da borda |
| ZAP passivo (`tests/dast/plano-producao.yaml`) | o que a borda acrescenta ou estraga: cookies, headers, páginas de desafio, divulgação de informação. Os filtros e justificativas são os do plano da imagem |
| Headers da borda (`scripts/cabecalhos_da_borda.py`) | HSTS desligado ou curto, ausência de CSP, `X-Frame-Options` ou `Referrer-Policy` |

**Valor, não só presença.** Hoje a produção responde `Strict-Transport-Security: max-age=0; includeSubDomains; preload`: o header existe e o HSTS está **desligado**. O script exige:

- `max-age` ≥ 180 dias;
- `X-Content-Type-Options: nosniff`;
- `X-Frame-Options: DENY`;
- `Referrer-Policy` restritiva;
- CSP com `frame-ancestors 'none'`, mais `default-src 'none'` nas respostas JSON.

Também detecta o desafio do Cloudflare (`cf-mitigated`) e orienta a criar uma regra de skip no WAF.

**Obrigatório desde 2026-10-07** (`[tool.b3datetime.quality] edge_headers_required = true`, #77). Uma regra desfeita no Cloudflare reprova o job, em vez de passar despercebida; antes da configuração, o modo `false` só avisava. A política de CSP conferida vale para toda página:

- `frame-ancestors 'none'`;
- `script-src` e `worker-src` efetivos sem `'unsafe-inline'`, `'unsafe-eval'`, `blob:`, `data:` ou curingas;
- `object-src` efetivo `'none'`;
- `base-uri` restrito;
- na API JSON, também `default-src 'none'`.

**Nenhum header de segurança pode vir repetido.** Durante a troca de regras, o `/docs` chegou a receber dois CSP, o antigo (com `'unsafe-inline'`) e o novo, além de `Referrer-Policy` e `X-Frame-Options` em dobro. Era uma regra criada com *Add* em vez de *Set*, com a regra antiga ainda valendo. A checagem guardava só o último valor de cada header e teria aprovado. Hoje a busca preserva as repetições, e cada header de segurança repetido reprova.

A borda envia três regras (API, `/docs`, `/redoc`; valores no README, seção Segurança). Só o `/redoc` tem `style-src 'unsafe-inline'`, exigência do ReDoc. O plano passivo de produção filtra a 10055 do ZAP só nessa URL, e quem vigia o `script-src` dela é esta checagem.

**Uma CSP pode quebrar a página que protege.** A primeira CSP global da borda deixou o `/docs` em branco e o `/redoc` quebrado (#75), e nenhum teste de HTTP percebeu. Por isso o pós-deploy também roda o teste em navegador (`test_documentacao_no_navegador.py`) com os headers reais da borda, e toda regra nova é validada no Chromium antes de ser recomendada.

**Nunca varredura ativa em produção.** O plano de produção é só passivo (~250 GETs de leitura, ~25 s). A ativa, com milhares de requisições hostis, roda apenas contra o container efêmero do CI.

## Tripwires: provar que o teste rodou

Um teste que deixa de rodar sem ninguém perceber é pior do que um teste que falha. Por isso:

| Tripwire | Onde | O que impede |
|---|---|---|
| Nenhum teste **pulado** em nenhum bloco | `Cobertura · combinada` (`scripts/consolidar_testes.py`) | Redis indisponível transformar a integração em "verde por skip" |
| Nenhum bloco com **zero** testes | idem | um diretório vazio ou um filtro errado passar despercebido |
| Caminhos `src/` no `coverage.xml` | idem | o SonarQube reportar 0% em silêncio |
| Nenhum teste E2E pulado | `E2E · contrato 100%` | uma resposta documentada ficar sem validação |
| Nenhum teste de diagrama pulado | `Documentação · diagramas` | um diagrama publicado sem render (Chromium ou `node_modules` ausentes viram `importorskip`/falha, nunca "verde por skip") |
| O Agentic Mermaid modelou nós | `tests/docs/test_agentic.py` | o `am verify` passar sobre um diagrama opaco, sem ter verificado nada |
| Pares cobertos = pares documentados | `tests/e2e/test_contrato.py` | rota ou código novo sem caso E2E |
| `ci-ok` só aceita pulo onde ele é o desenho | `CI OK` | um bloco pulado liberar a publicação |
| Toda operação do contrato alcançada com **2xx** pela varredura | `DAST · OWASP ZAP` (`scripts/dast_resumo.py`) | o ZAP "passar" sem ter atacado a lógica — como no `422` de `/v1/trading-days` |
| A produção serve o commit publicado (`build == GITHUB_SHA`) | `Produção · pós-deploy` | o pull automático do `latest` parar em silêncio |
| A documentação **renderiza** no navegador, com toda operação visível e sem violação de CSP | `E2E · contrato 100%` e `Produção · pós-deploy` (`test_documentacao_no_navegador.py`) | o `/docs` em branco com a suíte verde — aconteceu duas vezes |
| Todo endpoint do contrato com cenário **e** com amostras na carga | `Performance · k6` (`scripts/k6_resumo.py`) e `tests/unit/test_scripts_k6_resumo.py` | um limiar de p95 passar sobre um endpoint que nunca foi chamado |
| Todo arquivo do repositório lido pelos testes está no sandbox da mutação | `tests/architecture/test_convencoes.py` | a execução limpa do mutmut reprovar e derrubar o job antes de avaliar mutante algum (o push de #67) |
| Toda imagem base fixada por digest e acompanhada pelo Dependabot | `tests/unit/test_imagens_fixadas.py` | uma tag mutável trocar a imagem sem commit, ou um digest fixo congelar as correções de segurança |

## Invariantes e o teste que trava cada uma

Cada invariante do [`CLAUDE.md`](../CLAUDE.md) nasceu de um bug. Reverter qualquer uma faz o teste abaixo reprovar, e isso foi verificado, não suposto.

| Invariante | Bug que a originou | Teste que a trava |
|---|---|---|
| Nada faz I/O no import | o calendário quebrado matava o processo antes de o uvicorn abrir a porta (crash-loop sem log) | `integration/test_lifespan.py::test_import_nao_faz_io`, `architecture/test_import_sem_io.py` (I/O e imports pesados) |
| O cliente do Redis nunca vira `None` | Redis fora no arranque → 503 **para sempre**, mesmo depois de ele voltar | `unit/test_redis_service.py::test_reconecta_depois_que_o_redis_volta`, `e2e/test_resiliencia.py` |
| Cobertura ≠ primeira/última sessão | janela começando em feriado fazia a API rejeitar um período que ela responde | `unit/test_calendar_service.py::test_cobertura_e_sessoes_sao_distintas` |
| Tempo decorrido em instantes, não em relógio de parede | na volta do horário de verão, 2 h reais contavam 1 h e um cache vencido seguia servido (#61) | `unit/test_redis_cache.py::test_idade_atravessa_o_fim_do_horario_de_verao`, `property/test_cache_estado.py` |
| `is not None`, nunca truthiness | `""` e idade `0.0` lidos como ausência: Redis saudável virava 503 | `unit/test_redis_cache.py::test_string_vazia_e_um_valor_legitimo`, `::test_idade_zero_e_zero_e_nao_none` |
| Chave ausente (404) ≠ Redis fora (503) | a API dizia "Redis indisponível" quando faltava um `SET` | `unit/test_redis_service.py::test_chave_ausente_com_redis_no_ar_e_404`, `api/test_hours.py::test_404_quando_a_chave_nao_existe` |
| 502 só vem de `InvalidUpstreamValueError` | bug interno parecia dado ruim do Redis; bytes não-UTF-8 davam 500; `\d` aceitava dígito arábico (#59) | `api/test_health.py::test_validationerror_que_nao_vem_do_redis_nao_vira_502`, `api/test_hours.py::test_valor_nao_utf8_no_redis_e_502_e_nao_500`, `property/test_horarios.py` |
| `/v1/health` responde 503 em `unhealthy` | com 200 em todo estado, o `HEALTHCHECK` e as probes nunca viam falha | `api/test_health.py::test_unhealthy_responde_503` |
| `/v1/trading-days` limita o span | um período sem limite custava ~77 s de CPU e ~117 MB no event loop | `api/test_dates.py::test_span_acima_do_limite_e_400_imediato`, `unit/test_calendar_service.py::test_custo_do_complemento_nao_escala_com_o_numero_de_sessoes`, k6 |
| `scope["path"]` começa com `root_path` | atrás do Kong, todo asset dava 404 e o `/docs` ficava em branco | `api/test_proxy_prefix.py::test_static_atras_do_kong_com_strip_path_true`, `::test_paginas_referenciam_assets_que_respondem` |
| Sem redirect de barra final | o `Location` expunha o IP interno do upstream | `api/test_proxy_prefix.py::test_barra_final_nao_redireciona_para_host_interno` |
| O diretório estático só tem assets | montar o pacote servia `__init__.py` | `api/test_static.py::test_static_nao_serve_o_pacote` |
| Logging configurado no `lifespan`, não só no `python -m b3datetime` | a imagem sobe pelo `uvicorn --factory`; sem isso todo log INFO da aplicação sumia em produção, e os avisos saíam sem formato (#110) | `unit/test_contratos_internos.py::test_lifespan_da_app_popula_o_estado_sem_io`, o smoke da imagem e `e2e/test_metricas.py::test_log_do_arranque_sem_o_token` |
| `/metrics` desligado sem token válido, e `404` idêntico ao de rota inexistente | um endpoint de operação não pode existir por padrão nem denunciar que existe | `api/test_metrics.py::test_sem_token_valido_o_endpoint_responde_como_rota_inexistente`, `e2e/test_metricas.py::test_sem_metrics_token_o_endpoint_nao_existe` |
| Rótulo `route` é o template, nunca o caminho cru | um rótulo por caminho deixaria qualquer varredura criar séries sem limite | `unit/test_metrics.py::test_rotulo_de_rota`, `api/test_metrics.py::test_requisicoes_sao_contadas_por_template_de_rota` |
| Páginas de documentação sem script nem estilo inline | a CSP da borda (`script-src 'self'; style-src 'self'`) deixou o `/docs` em branco e o `/redoc` quebrado em produção (#75) | `api/test_documentacao.py`, `e2e/test_documentacao_no_navegador.py` |
| Docs nunca afirmam `apikey` obrigatório | a documentação exigia uma chave que a produção não pede | `api/test_openapi.py::test_sem_autenticacao_por_padrao`, `::test_esquema_apikey_quando_exigido` |
| A janela do calendário é móvel | a constante 2006 discordava da janela real e devolvia dado financeiro errado com 200 | `unit/test_validate_range.py`, os testes de domínio do E2E (nenhum ano fixo) |

## Checklist: endpoint novo

Um endpoint novo não passa no pipeline sem tudo isto, e cada item tem um teste que reprova se faltar:

| Item | O que reprova se faltar |
|---|---|
| Linha em `DOCUMENTED_CODES` (`tests/api/test_openapi.py`) | `test_openapi.py`: a rota vem de `app.routes` |
| Router novo em `ROUTERS` (`tests/architecture/test_convencoes.py`) | `test_routers_conhecidos_sao_todos_os_que_existem` |
| Caso E2E para cada par (operação, código) em `CASOS` (`tests/e2e/test_contrato.py`) | `test_cobertura_de_100_por_cento_do_contrato` |
| Snapshot regenerado (`PYTHONPATH=src python scripts/gerar_openapi.py`) | `test_snapshot_do_contrato_esta_em_dia`; e o oasdiff, se for breaking sem bump de MAJOR |
| Entrada em `ENDPOINTS` de `tests/load/smoke.js` | `test_o_script_do_k6_cobre_toda_operacao_do_contrato` |
| Parâmetros com `openapi_examples` que respondem 2xx | o tripwire do DAST: operação alcançada só com 4xx reprova |
| Lógica fora do corpo decorado com `@router.get` | a mutação: o mutmut não muta funções decoradas, e a lógica ficaria sem teste de mutação |
| Exemplo no README, se for público | `e2e/test_exemplos_do_readme.py` executa os exemplos que existirem |

Endpoint **de operação**, fora do contrato (`include_in_schema=False`, como o `/metrics`): as linhas de contrato, E2E 100%, k6 e DAST não se aplicam, porque não há operação no OpenAPI. Os testes dele são próprios, nos blocos unitário, de componente, de integração e E2E, e no smoke da imagem.

## Decisões

Registro curto das escolhas, no formato *contexto → decisão → por quê*.

| Tema | Decisão | Por quê |
|---|---|---|
| Mutação | **mutmut 3** (não cosmic-ray) | Configuração no `pyproject.toml`, trampolins rápidos e `export-cicd-stats` para o gate. O cosmic-ray pediria banco de sessão e orquestração própria. O preço foi renomear o pacote: o mutmut recusa um pacote chamado `src` (#52) |
| Layout do pacote | `src/b3datetime/` | Exigido pelo mutmut; também tira a ambiguidade de "`src` é diretório ou pacote?" de mypy, coverage e import-linter |
| Arquitetura | **import-linter** + regras próprias de AST (não tach nem pytestarch) | Contratos declarativos no `pyproject.toml`, maduro, com camadas, independência e `forbidden`. O que o grafo de imports não vê (I/O no import, `Depends(get_settings)`) virou teste de AST e audit hook |
| Fuzzing da API | **Schemathesis** em processo | Gera casos do próprio OpenAPI e valida status, schema e content-type, sem servidor, no bloco property-based |
| Property-based | **Hypothesis** com perfis `dev`/`ci`/`mutation` | Seed do CI = `run_id`: um re-run reproduz e cada push explora entradas novas. O perfil da mutação é determinístico |
| DAST | **OWASP ZAP** (Automation Framework) em container fixado por digest | Plano declarativo versionado, filtros com justificativa, export da árvore de sites para o tripwire. Container em vez de action: Dependabot e teste de imagens fixadas de graça |
| Carga | **k6** (não Locust), também em container | Limiares declarativos com exit code, sem escrever um runner. Taxa constante e limiar relativo para conviver com o runner compartilhado |
| SAST | bandit + CodeQL + zizmor + regras `S` do ruff; **Semgrep não adotado** | Seria o quarto motor de SAST Python, com custo de triagem e sem regra exclusiva relevante |
| Contrato | snapshot versionado em `tests/contract/openapi.json` (não asset de release) | O diff do commit mostra toda mudança de contrato; o oasdiff compara com o snapshot da última tag |
| Headers de segurança | **na borda** (Cloudflare), verificados no pós-deploy | Um dono só evita headers duplicados ou divergentes; o DAST da imagem os rebaixa a informativo e o pós-deploy confere os valores |
| Imagem testada | um artefato só (`docker save`) para smoke, Trivy, E2E, DAST e k6 | Todos exercitam exatamente os mesmos bits. Reconstruir do cache dava os mesmos passos, mas não necessariamente os mesmos bits |
| Gate | `ci-ok` único, que em push só aceita pulo do `dependency-review` | Um bloco pulado não pode liberar a publicação |
| Diagramas | mermaid.js **12.1.0** (a versão do bundle do GitHub) no Chromium, com o `initialize` do GitHub; **Agentic Mermaid** para estrutura e fatos | Validar em outra versão aprovou diagramas que o GitHub desenhava diferente. O Agentic Mermaid não reproduz o GitHub (layout próprio), mas lê a semântica de volta e pega estouro de rótulo e de grupo; o render oficial mede o que o leitor vê. O pin do mermaid só sobe quando o bundle do GitHub subir (o Dependabot ignora minor e major dele) |
| Métricas | **`prometheus_client`** com um `CollectorRegistry` por app; token Bearer via `METRICS_TOKEN`; desligado (`404`) por padrão; fora do OpenAPI | Formato que todo coletor lê, sem agente nem SDK de fornecedor. O registry por app isola as instâncias de teste (o global acumularia entre elas). Sem token, o endpoint não existe, e a API pública não ganha um alvo novo por padrão |
| Agentic Mermaid | fixado no **0.4.1** | O 0.5.x devolve `INTERNAL_ERROR` ("No certified layout") no mapa de módulos do README, inclusive na versão já aprovada dele, que o render fiel ao GitHub aceita: é o motor de layout do próprio `am`. O Dependabot ignora minor e major dele até uma versão certificar o diagrama (#106) |
| Sintaxe só do 3.15, e t-strings | **fora**, por enquanto: nem a palavra-chave `lazy` (PEP 810), nem o `[*x for x in xs]` da PEP 798, nem t-strings (PEP 750, 3.14) | O SonarQube ainda lê o código com a gramática do 3.14 (`No explicit support for version 3.15` no log). A sintaxe nova seria erro de parse, e o arquivo sairia da análise. As t-strings ele lê, mas não enxerga os nomes usados dentro delas: o `documentacao.py` com t-strings deu 4 falsos positivos de parâmetro não usado (S1172). Os recursos do 3.15 que não mudam a gramática entram: `__lazy_modules__` (a forma compatível da PEP 810) e o `frozendict` (#118, #119) |
| Navegador nos testes | **Playwright** (Chromium headless), num `requirements-browser.txt` à parte | Única forma de provar que uma página *renderiza*: a CSP age no navegador, não no HTTP. Fica fora do `requirements-dev.txt` porque só os jobs que abrem navegador precisam dele, e de um Chromium baixado à parte |

## Números atuais

Medidos em 2026-12-12, na v2.2.1 com a modernização do #116, em Python 3.15 (contagens com `pytest --co -q tests/<bloco>`; mutação, E2E e diagramas executados localmente com as mesmas versões do CI).

| Métrica | Valor |
|---|---|
| Testes em processo | **732**: unitários 421 · componente 201 · integração 36 · property-based 25 (500 exemplos cada no CI) · arquitetura 49 |
| Testes E2E | 75 contra a imagem, 5 deles no navegador; 53 contra a produção (22 exigem containers ou o token de métricas) |
| Diagramas | 188 testes sobre os 15 diagramas dos `.md` e os 4 modelos da skill (estilo, Agentic Mermaid e render fiel ao GitHub nos modos claro e escuro) |
| Cobertura de linhas e ramos | **100%** (`src/b3datetime`) |
| Import da app | `import b3datetime.main` + `create_app()`: ~180 ms e 524 módulos, sem pandas, numpy, `exchange_calendars` nem redis (eram ~400 ms e 1132; imports preguiçosos, #118) |
| Mutação | **99,92%** (1182 de 1183; o sobrevivente é o equivalente documentado `redirect_slashes=None`) |
| Contrato | 8 operações · 23 pares (operação, código) · 100% com caso E2E |
| DAST | 8 de 8 operações com 2xx · 0 alertas Low ou acima |
| Carga | ~97 req/s · p95 de 1 a 9 ms por endpoint · health sob carga ≤ 1,5× o ocioso |
| SonarQube | quality gate OK · 0 issues · 0 hotspots · duplicação 0,0% |
| Tempo até publicar | ~9 min (caminho crítico: testes → cobertura → imagem → DAST, com ~4 min de ZAP) |

## Como rodar localmente

O runtime é Python 3.15. Sem um 3.15 no host, use a mesma base da imagem:

```bash
docker run --rm -v "$PWD":/app -w /app python:3.15-slim sh -c \
  'pip install -q -r requirements-dev.txt && python -m pytest'
```

Ali, a integração (sem Redis), o navegador (sem Playwright) e os diagramas (sem `git`, de onde vem a lista de `.md` publicados) são pulados, com o motivo no relatório. Antes do pulo, a falta do `git` derrubava a coleta inteira, e isso desde a `python:3.14-alpine`, que também não o tinha.

Com um 3.15 (por exemplo, `uv venv --python 3.15 .venv`):

```bash
python -m pytest                      # unitários + componente + integração, com o gate de 90%
python -m pytest tests/unit           # um bloco só (a cobertura parcial reprova o gate: use --cov-fail-under=0)
python -m pytest tests/integration    # precisa de Redis em localhost:6379 (db 15) para não pular
HYPOTHESIS_PROFILE=ci python -m pytest tests/property --cov-fail-under=0   # como no CI (500 exemplos)
HYPOTHESIS_PROFILE=mutation mutmut run && mutmut results   # mutação (sem Redis: a integração fica fora da seleção)
mutmut export-cicd-stats && mutmut results > s.txt && python scripts/mutation_gate.py mutants/mutmut-cicd-stats.json s.txt
docker run -d --rm -p 6379:6379 redis:8.10-alpine   # um Redis descartável para a integração

docker build -t b3datetime:e2e . && E2E_IMAGE=b3datetime:e2e python -m pytest -m e2e tests/e2e --no-cov

npm ci --prefix tests/docs --ignore-scripts                  # diagramas: mermaid.js do GitHub + Agentic Mermaid
python -m pytest tests/docs -m "not e2e" --no-cov            # design system, Agentic Mermaid e render claro/escuro
python -m tests.docs.renderizador --saida /tmp/diagramas     # só o render: capturas + relatorio.json (escala, contraste)
```

DAST e performance, como no CI (o ZAP leva ~3 min, dos quais ~2 de varredura ativa; o k6, ~35 s):

```bash
docker build -t b3datetime:ci . && IMAGE=b3datetime:ci docker compose -f tests/stack/compose.yaml up -d --wait
docker build -t b3datetime-zap tests/dast && mkdir -p zap && chmod 777 zap
docker run --rm --network b3stack_default -v "$PWD/tests/dast:/zap/plano:ro" -v "$PWD/zap:/zap/wrk:rw" \
  b3datetime-zap zap.sh -cmd -autorun /zap/plano/plano-imagem.yaml
python scripts/dast_resumo.py zap/zap.json zap/arvore.yaml tests/contract/openapi.json
docker build -t b3datetime-k6 tests/load && mkdir -p k6 && chmod 777 k6
docker run --rm --network b3stack_default -v "$PWD/tests/load:/scripts:ro" -v "$PWD/k6:/out:rw" \
  b3datetime-k6 run --quiet --summary-export=/out/k6.json /scripts/smoke.js
python scripts/k6_resumo.py k6/k6.json tests/load/smoke.js tests/contract/openapi.json
IMAGE=b3datetime:ci docker compose -f tests/stack/compose.yaml down -v
```
