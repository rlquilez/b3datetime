"""Middleware que restaura o prefixo do proxy em ``scope["path"]``.

Contrato ASGI: ``path`` é o caminho completo e ``root_path`` é o prefixo em que a
aplicação está montada — logo ``path`` sempre começa com ``root_path``. O Starlette
(>= 0.35) depende disso: ``get_route_path()`` obtém o caminho roteável removendo
``root_path`` do início de ``path``, e só remove se ``path`` de fato começar com ele.

Atrás do Kong com ``strip_path: true`` (o padrão) o prefixo chega removido: ``path`` é
``/docs`` enquanto ``ROOT_PATH`` — necessário para que ``servers`` do OpenAPI e o
"Try it out" do Swagger apontem para ``/<prefixo>`` — grava ``root_path="/<prefixo>"``
no scope. As rotas simples ainda casavam (a remoção era um
no-op), mas o ``Mount("/static")`` propagava ``root_path="/<prefixo>/static"`` para o
``StaticFiles``, que não conseguia removê-lo e procurava ``static/<arquivo>`` dentro do
diretório de assets: 404 em todos os assets, documentação em branco em produção. O
redirect de barra final sofria do mesmo mal e montava o ``Location`` sem o prefixo.

Este middleware recompõe ``path`` (e ``raw_path``) prefixando ``root_path`` quando ele
ainda não está lá. É exatamente o que o uvicorn faz com ``--root-path``; com
``strip_path: false`` ou ``--root-path`` o prefixo já vem em ``path`` e nada muda, então
as duas configurações do Kong funcionam.

Com ``ROOT_PATH`` configurado, é também este middleware que grava ``scope["root_path"]``,
sobrescrevendo o que o servidor informou. Era o que o parâmetro ``root_path`` do
``FastAPI()`` fazia no ``__call__``; o parâmetro está obsoleto desde o FastAPI 0.146 (#104).

Ressalva: ``ROOT_PATH`` não pode ser prefixo de uma rota da própria API (``/v1``,
``/docs``, ``/redoc``, ``/static``, ``/openapi.json``, ``/metrics``) — a heurística "já
começa com o prefixo" ficaria ambígua.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

# Só scopes que têm caminho. O scope de lifespan não tem ``path``.
_PREFIXABLE_TYPES = frozenset({"http", "websocket"})


class RootPathPrefixMiddleware:
    """Garante ``scope["path"].startswith(scope["root_path"])``."""

    def __init__(self, app: ASGIApp, root_path: str = "") -> None:
        self.app = app
        # O ROOT_PATH já normalizado (sem barra final); "" deixa o do servidor.
        self.root_path = root_path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in _PREFIXABLE_TYPES:
            if self.root_path:
                scope["root_path"] = self.root_path
            # Sem `root_path` no scope (None ou ""), não há prefixo a repor.
            root_path: str = scope.get("root_path", "")  # pragma: no mutate - None é equivalente
            path: str = scope["path"]
            if root_path and path != root_path and not path.startswith(root_path + "/"):
                scope["path"] = root_path + path
                raw_path: bytes | None = scope.get("raw_path")
                if raw_path is not None:
                    prefixo = root_path.encode("utf-8")  # pragma: no mutate - "UTF-8" é equivalente
                    scope["raw_path"] = prefixo + raw_path
        await self.app(scope, receive, send)
