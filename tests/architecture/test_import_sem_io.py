"""Invariante "nada faz I/O no import", provada por audit hook — não por cronômetro.

O ``import b3datetime.main`` roda num subprocesso com ``sys.addaudithook`` instalado antes,
num diretório de trabalho temporário que tem um ``.env`` plantado. O hook registra cada
evento de auditoria do interpretador; o teste reprova se houver:

* qualquer atividade de rede (``socket.*``) — o import conectava no Redis;
* qualquer subprocesso;
* qualquer arquivo aberto no diretório de trabalho — é onde mora o ``.env``, que o
  pydantic-settings lia no import quando havia ``Settings()`` em nível de módulo.

Abrir módulos Python é esperado e não conta. O teste de integração ``test_import_nao_faz_io``
complementa este com a prova comportamental (Redis numa porta fechada).

O segundo teste trava os imports preguiçosos (PEP 810, #118): importar a app e criá-la sem
``lifespan`` não carrega as dependências pesadas que só o ``lifespan`` usa. Um ``import``
comum novo, no nível de qualquer módulo, desfaria o ganho (~390 ms e ~600 módulos) em
silêncio.
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src"

SONDA = textwrap.dedent("""
    import json, os, sys
    eventos = []
    def hook(evento, args):
        if evento.startswith("socket.") or evento in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn"):
            eventos.append([evento, repr(args[:2])])
        elif evento == "open" and isinstance(args[0], (str, bytes)):
            caminho = os.path.abspath(os.fsdecode(args[0]))
            if caminho.startswith(os.getcwd() + os.sep):
                eventos.append([evento, caminho])
    sys.addaudithook(hook)
    import b3datetime.main  # noqa: F401
    print(json.dumps(eventos))
""")


# Só o lifespan usa: o calendário BVMF (exchange_calendars, sobre pandas e numpy) e o
# cliente do Redis.
PESADOS = ("exchange_calendars", "pandas", "numpy", "redis")

SONDA_PESADOS = textwrap.dedent(f"""
    import json, sys
    import b3datetime.main
    b3datetime.main.create_app()
    print(json.dumps(sorted(m for m in {PESADOS!r} if m in sys.modules)))
""")


def _rodar(sonda: str, cwd: Path) -> object:
    proc = subprocess.run(  # noqa: S603 - comando fixo, sem entrada externa
        [sys.executable, "-c", sonda],
        cwd=cwd,
        env={"PYTHONPATH": str(SRC), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_importar_a_app_nao_abre_socket_subprocesso_nem_le_o_env(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("TIMEZONE=Fuso/Inexistente\nREDIS_URL_ENV=redis://10.0.0.1:1\n")
    eventos = _rodar(SONDA, tmp_path)
    assert eventos == [], f"o import fez I/O proibido: {eventos}"


def test_criar_a_app_sem_lifespan_nao_carrega_as_dependencias_pesadas(tmp_path: Path) -> None:
    carregados = _rodar(SONDA_PESADOS, tmp_path)
    assert carregados == [], f"import comum de dependência pesada no nível do módulo: {carregados}"
