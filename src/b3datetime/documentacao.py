"""Páginas de documentação (``/docs`` e ``/redoc``) compatíveis com uma CSP estrita.

O ``get_swagger_ui_html`` do FastAPI inicializa o Swagger UI com um ``<script>`` inline, e
o ``get_redoc_html`` põe um ``<style>`` inline na página. Sob a CSP da borda —
``script-src 'self'; style-src 'self'`` —, o ``/docs`` ficou em branco e o ``/redoc``
quebrado em produção, com a suíte inteira verde (#75). Aqui nenhuma das duas páginas tem
script ou estilo inline: a inicialização do Swagger UI está em
``static/assets/swagger-init.js`` (lê a URL do contrato de ``data-openapi-url``) e o
estilo da página do ReDoc, em ``static/assets/documentacao.css``.

O que só a borda pode liberar: o ReDoc injeta estilos em tempo de execução
(styled-components), então ``/redoc`` exige ``style-src 'unsafe-inline'``.

O ReDoc é o 3.x (#111): o bundle é um módulo ES (``<script type="module">``; como script
clássico a página fica em branco) e a busca, que não tem mais como ser desligada, roda na
própria página. A do 2.x criava um worker a partir de ``blob:``, que ``script-src 'self'``
bloqueia, e ficava desligada. A telemetria, ligada por padrão no 3.x, sai com
``disable-telemetry="true"`` (o valor literal ``true``; o atributo sozinho não desliga):
sem ela, a página tentaria mandar dados de uso para a Redocly, e o ``connect-src 'self'``
da borda bloquearia a cada visita.

Os caminhos são relativos (``./``): o navegador os resolve contra a URL pública, com ou
sem o prefixo do Kong (ver ``OPENAPI_RELATIVE_URL`` em ``main.py``).

Os modelos são t-strings (PEP 750), e :func:`_html` escapa **toda** interpolação (#119).
Antes, ``escape()`` era chamado à mão em cada valor variável, e um campo novo esquecido seria
XSS na página de documentação. Agora não há como interpolar sem escapar, e um nome errado no
modelo é erro estático (ruff F821), não ``KeyError`` em execução. Entre o #119 e o #121 os
modelos usaram ``format_map``, porque o SonarQube 26.11 não enxergava os nomes usados dentro
de t-strings.
"""

from html import escape
from string.templatelib import Interpolation, Template, convert

from b3datetime.static import DOCS_CSS, FAVICON, REDOC_JS, SWAGGER_CSS, SWAGGER_INIT_JS, SWAGGER_JS


def _html(modelo: Template) -> str:
    """Junta o modelo, escapando cada interpolação (com a conversão e o formato pedidos)."""
    return "".join(
        escape(format(convert(parte.value, parte.conversion), parte.format_spec))
        if isinstance(parte, Interpolation)
        else parte
        for parte in modelo
    )


def pagina_swagger(titulo: str, openapi_url: str) -> str:
    """HTML de ``/docs``: o Swagger UI, sem script inline."""
    return _html(t"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<link rel="stylesheet" href="./static/{SWAGGER_CSS}">
<link rel="icon" href="./static/{FAVICON}">
</head>
<body>
<div id="swagger-ui" data-openapi-url="{openapi_url}"></div>
<script src="./static/{SWAGGER_JS}"></script>
<script src="./static/{SWAGGER_INIT_JS}"></script>
</body>
</html>
""")


def pagina_redoc(titulo: str, openapi_url: str) -> str:
    """HTML de ``/redoc``: o ReDoc 3, sem estilo inline e sem telemetria."""
    return _html(t"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{titulo}</title>
<link rel="stylesheet" href="./static/{DOCS_CSS}">
<link rel="icon" href="./static/{FAVICON}">
</head>
<body>
<noscript>O ReDoc precisa de JavaScript para exibir a documentação.</noscript>
<redoc spec-url="{openapi_url}" disable-telemetry="true"></redoc>
<script type="module" src="./static/{REDOC_JS}"></script>
</body>
</html>
""")
