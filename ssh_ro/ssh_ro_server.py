"""MCP SSH de SOLO LECTURA para el servidor Odoo de pruebas.

Config por variables de entorno (o archivo indicado en SSH_ENV_FILE):
  SSH_NAME          nombre lógico (default: srv)
  SSH_HOST          ej. 10.0.0.10
  SSH_PORT          default 22
  SSH_USER          ej. usuario
  SSH_KEY_FILE      ruta a llave privada (preferido)
  SSH_KEY_PASSPHRASE opcional
  SSH_PASSWORD      alternativa a la llave
  SSH_COMPOSE_DIR   dir del docker-compose (ej. /home/usuario/odoo)
  SSH_KNOWN_HOSTS   default: known_hosts junto a este archivo
  SSH_TIMEOUT       segundos por comando (default 60)
"""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path

import paramiko
from mcp.server.fastmcp import FastMCP

HERE = Path(__file__).resolve().parent

try:
    from dotenv import load_dotenv

    load_dotenv(os.environ.get("SSH_ENV_FILE") or HERE / ".env.ssh")
except ImportError:
    pass

NAME = os.environ.get("SSH_NAME", "srv")
HOST = os.environ.get("SSH_HOST", "")
PORT = int(os.environ.get("SSH_PORT", "22"))
USER = os.environ.get("SSH_USER", "")
KEY_FILE = os.environ.get("SSH_KEY_FILE") or None
KEY_PASS = os.environ.get("SSH_KEY_PASSPHRASE") or None
PASSWORD = os.environ.get("SSH_PASSWORD") or None
COMPOSE_DIR = os.environ.get("SSH_COMPOSE_DIR", "")
KNOWN_HOSTS = Path(os.environ.get("SSH_KNOWN_HOSTS") or HERE / "known_hosts")
TIMEOUT = int(os.environ.get("SSH_TIMEOUT", "60"))
MAX_OUT = 60_000

mcp = FastMCP(f"ssh_ro_{NAME}")

# ---------------------------------------------------------------- validación
FORBIDDEN_TOKENS = [";", "&&", "||", ">", "<", "$", "`", "(", ")", "\n", "\r", "&"]
SIMPLE = {
    "cat", "head", "grep", "egrep", "zgrep", "zcat", "ls", "wc", "stat", "df", "du",
    "free", "uptime", "ps", "sort", "uniq", "cut", "tr", "hostname", "whoami", "date",
    "uname", "nproc", "id", "awk_disabled",
}
SIMPLE.discard("awk_disabled")
DOCKER_RO = {"ps", "logs", "inspect", "images", "top", "stats", "version", "info"}
COMPOSE_RO = {"ps", "logs", "config", "images", "top", "ls"}


class Denied(ValueError):
    pass


def _check_follow(args: list[str]) -> None:
    for a in args:
        if a in ("-f", "-F", "--follow") or (a.startswith("-") and not a.startswith("--") and ("f" in a[1:] or "F" in a[1:])):
            raise Denied("follow (-f/-F) no permitido")


def _check_segment(tokens: list[str]) -> None:
    if not tokens:
        raise Denied("segmento vacío")
    cmd, args = tokens[0], tokens[1:]

    if cmd == "sort" and any(a == "-o" or a.startswith("--output") or (a.startswith("-o") and len(a) > 2) for a in args):
        raise Denied("sort -o (escritura) no permitido")
    if cmd == "uniq" and len([a for a in args if not a.startswith("-")]) > 1:
        raise Denied("uniq con archivo de salida no permitido")
    if cmd in SIMPLE:
        return
    if cmd == "tail":
        _check_follow(args)
        return
    if cmd == "find":
        bad = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprintf", "-fls", "-fprint0"}
        if bad & set(args):
            raise Denied("find con acciones de escritura/ejecución no permitido")
        return
    if cmd == "journalctl":
        _check_follow(args)
        return
    if cmd == "systemctl":
        if not args or args[0] not in ("status", "is-active", "is-enabled", "list-units", "list-timers"):
            raise Denied("systemctl: solo status/is-active/is-enabled/list-units/list-timers")
        return
    if cmd == "pip" or cmd == "pip3":
        if not args or args[0] not in ("show", "list", "freeze"):
            raise Denied("pip: solo show/list/freeze")
        return
    if cmd in ("python", "python3"):
        if args not in (["--version"], ["-V"]):
            raise Denied("python: solo --version")
        return
    if cmd == "docker":
        _check_docker(args)
        return
    raise Denied(f"comando no permitido: {cmd}")


def _check_docker(args: list[str]) -> None:
    if not args:
        raise Denied("docker sin subcomando")
    sub, rest = args[0], args[1:]
    if sub == "compose":
        # saltar flags globales -f/-p con su valor
        i = 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 2 if rest[i] in ("-f", "--file", "-p", "--project-name") else 1
        if i >= len(rest):
            raise Denied("docker compose sin subcomando")
        csub, crest = rest[i], rest[i + 1:]
        if csub in COMPOSE_RO:
            if csub == "logs":
                _check_follow(crest)
            return
        if csub == "exec":
            _exec_inner(crest, compose=True)
            return
        raise Denied(f"docker compose {csub} no permitido")
    if sub in DOCKER_RO:
        if sub == "logs":
            _check_follow(rest)
        if sub == "stats" and "--no-stream" not in rest:
            raise Denied("docker stats requiere --no-stream")
        return
    if sub == "exec":
        _exec_inner(rest, compose=False)
        return
    raise Denied(f"docker {sub} no permitido")


def _exec_inner(rest: list[str], compose: bool) -> None:
    i = 0
    while i < len(rest) and rest[i].startswith("-"):
        if rest[i] in ("-it", "-i", "-t", "--interactive", "--tty"):
            raise Denied("exec interactivo no permitido")
        i += 2 if rest[i] in ("-u", "--user", "-w", "--workdir", "-e", "--env", "--index") else 1
    if i >= len(rest) - 1:
        raise Denied("exec: falta contenedor o comando")
    inner = rest[i + 1:]
    if inner[0] in ("sh", "bash", "ash", "zsh", "su", "sudo"):
        raise Denied("shells no permitidas en exec")
    _check_segment(inner)


def validate(command: str) -> str:
    command = command.strip()
    if not command:
        raise Denied("comando vacío")
    # '|' permitido como pipe; '||' bloqueado arriba
    for t in FORBIDDEN_TOKENS:
        if t in command:
            raise Denied(f"carácter/secuencia prohibida: {t!r}")
    for seg in command.split("|"):
        try:
            tokens = shlex.split(seg)
        except ValueError as e:
            raise Denied(f"comillas mal formadas: {e}")
        if tokens and tokens[0] in ("sudo", "su", "sh", "bash"):
            raise Denied("sudo/shell no permitido")
        _check_segment(tokens)
    return command


# ---------------------------------------------------------------- SSH
_client: paramiko.SSHClient | None = None


def _connect() -> paramiko.SSHClient:
    global _client
    if _client is not None:
        t = _client.get_transport()
        if t is not None and t.is_active():
            return _client
    if not HOST or not USER:
        raise RuntimeError("Faltan SSH_HOST / SSH_USER")
    c = paramiko.SSHClient()
    if KNOWN_HOSTS.exists():
        c.load_host_keys(str(KNOWN_HOSTS))
    # Primer uso: registra la huella (TOFU). Luego rechaza cambios de huella.
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(
        HOST, port=PORT, username=USER,
        key_filename=KEY_FILE, passphrase=KEY_PASS, password=PASSWORD,
        timeout=15, banner_timeout=15, auth_timeout=15,
        look_for_keys=KEY_FILE is None and PASSWORD is None,
        allow_agent=True,
    )
    try:
        c.save_host_keys(str(KNOWN_HOSTS))
    except OSError:
        pass
    _client = c
    return c


def _run(cmd: str) -> dict:
    c = _connect()
    full = f"cd {shlex.quote(COMPOSE_DIR)} && {cmd}" if COMPOSE_DIR else cmd
    _, out, err = c.exec_command(full, timeout=TIMEOUT)
    o = out.read().decode("utf-8", "replace")
    e = err.read().decode("utf-8", "replace")
    rc = out.channel.recv_exit_status()
    trunc = len(o) > MAX_OUT
    return {
        "exit_code": rc,
        "stdout": o[-MAX_OUT:] if trunc else o,
        "stderr": e[-5000:],
        "truncated": trunc,
    }


# ---------------------------------------------------------------- tools
@mcp.tool()
def ssh_ping() -> dict:
    """Prueba la conexión SSH (hostname, usuario, uptime). Solo lectura."""
    r = _run("hostname && whoami && uptime")
    lines = r["stdout"].strip().splitlines() + ["", "", ""]
    return {
        "host": lines[0],
        "user": lines[1],
        "uptime": lines[2],
        "compose_dir": COMPOSE_DIR or None,
        "stderr": r["stderr"] or None,
    }


@mcp.tool()
def ssh_run(command: str) -> dict:
    """Ejecuta un comando de SOLO LECTURA en el servidor Odoo de pruebas.

    Se ejecuta dentro de SSH_COMPOSE_DIR (docker compose funciona sin -f).
    Permitidos: cat, head, tail (sin -f), grep, zgrep, zcat, ls, find (sin -exec/-delete),
    wc, stat, df, du, free, uptime, ps, sort, uniq, cut, tr, hostname, whoami, date, uname,
    journalctl (sin -f), systemctl status/is-active/list-units, pip show/list/freeze,
    python --version, docker ps/logs/inspect/images/top/stats --no-stream/version/info,
    docker compose ps/logs/config/images/top/ls,
    docker [compose] exec <contenedor> <comando de lectura de la lista>.
    Pipes '|' permitidos. Prohibido: ; & && || > < $ ` ( ) sudo, shells, escritura.
    """
    try:
        validate(command)
    except Denied as e:
        return {"denied": str(e)}
    # sin TTY por SSH: docker compose exec necesita -T
    if "docker compose exec " in command and " -T" not in command:
        command = command.replace("docker compose exec ", "docker compose exec -T ")
    return _run(command)


def main() -> None:
    if not HOST or not USER:
        print("ssh_ro: faltan SSH_HOST/SSH_USER", file=sys.stderr)
    mcp.run()


if __name__ == "__main__":
    main()
