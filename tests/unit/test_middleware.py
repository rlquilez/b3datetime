"""RootPathPrefixMiddleware: recompõe o prefixo removido pelo proxy no scope ASGI."""

from __future__ import annotations

from typing import Any

import pytest
from starlette.types import Message, Receive, Scope, Send

from b3datetime.middleware import RootPathPrefixMiddleware


async def _run(scope: dict[str, Any], root_path: str = "") -> dict[str, Any]:
    """Executa o middleware sobre um app fake e devolve o scope que ele recebeu."""
    seen: dict[str, Any] = {}

    async def inner(sc: Scope, _receive: Receive, _send: Send) -> None:
        seen.update(sc)

    async def receive() -> Message:
        return {"type": "http.request"}

    async def send(_message: Message) -> None:
        return None

    await RootPathPrefixMiddleware(inner, root_path=root_path)(scope, receive, send)
    return seen


@pytest.mark.parametrize(
    ("root_path", "path", "esperado"),
    [
        pytest.param("", "/docs", "/docs", id="sem-root_path"),
        pytest.param("/p", "/docs", "/p/docs", id="prefixo-removido-pelo-proxy"),
        pytest.param("/p", "/p/docs", "/p/docs", id="prefixo-ja-presente"),
        pytest.param("/p", "/p", "/p", id="path-igual-ao-prefixo"),
        pytest.param("/p", "/pdocs", "/p/pdocs", id="prefixo-so-como-substring"),
    ],
)
async def test_path_passa_a_comecar_com_root_path(root_path: str, path: str, esperado: str) -> None:
    scope = {"type": "http", "root_path": root_path, "path": path, "raw_path": path.encode()}
    seen = await _run(scope)
    assert seen["path"] == esperado
    assert seen["raw_path"] == esperado.encode()
    assert seen["root_path"] == root_path


async def test_websocket_tambem_e_prefixado() -> None:
    seen = await _run({"type": "websocket", "root_path": "/p", "path": "/ws", "raw_path": b"/ws"})
    assert seen["path"] == "/p/ws"
    assert seen["raw_path"] == b"/p/ws"


async def test_lifespan_passa_intocado() -> None:
    """O scope de lifespan não tem `path`; o middleware não pode nem tentar lê-lo."""
    assert await _run({"type": "lifespan"}) == {"type": "lifespan"}


async def test_sem_raw_path_so_path_e_alterado() -> None:
    seen = await _run({"type": "http", "root_path": "/p", "path": "/docs"})
    assert seen["path"] == "/p/docs"
    assert "raw_path" not in seen


@pytest.mark.parametrize(
    ("do_servidor", "path", "esperado"),
    [
        pytest.param("", "/docs", "/b3/docs", id="servidor-sem-root_path"),
        pytest.param("/outro", "/docs", "/b3/docs", id="servidor-com-outro-root_path"),
        pytest.param("/b3", "/b3/docs", "/b3/docs", id="kong-strip_path-false"),
    ],
)
async def test_root_path_configurado_sobrescreve_o_do_servidor(
    do_servidor: str, path: str, esperado: str
) -> None:
    """Com ROOT_PATH, o middleware grava ``scope["root_path"]`` antes de prefixar — o que o
    ``FastAPI(root_path=...)`` fazia no ``__call__`` até ficar obsoleto (#104)."""
    scope = {"type": "http", "root_path": do_servidor, "path": path, "raw_path": path.encode()}
    seen = await _run(scope, root_path="/b3")
    assert seen["root_path"] == "/b3"
    assert seen["path"] == esperado
    assert seen["raw_path"] == esperado.encode()


async def test_root_path_configurado_nao_toca_o_lifespan() -> None:
    assert await _run({"type": "lifespan"}, root_path="/b3") == {"type": "lifespan"}
