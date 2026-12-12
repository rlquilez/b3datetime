"""Autenticação de ``/metrics``: só o token exato, em qualquer caixa do esquema, passa.

Propriedades sobre tokens gerados no alfabeto do b64token (RFC 6750):

* o próprio token, com ``Bearer`` em qualquer caixa e espaços em volta, **autoriza**;
* qualquer outro token — inclusive prefixos e extensões do certo — **não autoriza**;
* nenhum header, por mais estranho (não-ASCII, caracteres de controle), **levanta**: a
  verificação roda em toda requisição a ``/metrics`` e uma exceção viraria 500;
* um token gerado no alfabeto e com o tamanho mínimo é sempre aceito pela configuração.
"""

from __future__ import annotations

from hypothesis import assume, given
from hypothesis import strategies as st

from b3datetime.metrics import TOKEN_MIN_LENGTH, effective_token, is_authorized, token_problem

ALFABETO = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~+/"
TOKENS = st.builds(
    lambda corpo, iguais: corpo + "=" * iguais,
    st.text(alphabet=ALFABETO, min_size=TOKEN_MIN_LENGTH, max_size=96),
    st.integers(min_value=0, max_value=2),
)
ESQUEMA = st.sampled_from(["Bearer", "bearer", "BEARER", "bEaReR"])
ESPACOS = st.text(alphabet=" \t", max_size=3)


@given(TOKENS)
def test_token_do_alfabeto_e_aceito_na_configuracao(token: str) -> None:
    assert token_problem(token) is None
    assert effective_token(token) == token


@given(TOKENS, ESQUEMA, ESPACOS, ESPACOS)
def test_o_token_certo_autoriza(token: str, esquema: str, antes: str, depois: str) -> None:
    assert is_authorized(f"{antes}{esquema} {token}{depois}", token)


@given(TOKENS, TOKENS, ESQUEMA)
def test_outro_token_nao_autoriza(certo: str, outro: str, esquema: str) -> None:
    assume(outro != certo)
    assert not is_authorized(f"{esquema} {outro}", certo)


@given(TOKENS, st.text(alphabet=ALFABETO, min_size=1, max_size=4))
def test_prefixo_ou_extensao_nao_autoriza(token: str, extra: str) -> None:
    assert not is_authorized(f"Bearer {token}{extra}", token)
    assert not is_authorized(f"Bearer {token[: -len(extra)]}", token)


@given(st.text(), TOKENS)
def test_nunca_levanta(header: str, token: str) -> None:
    assert is_authorized(header, token) in (True, False)
