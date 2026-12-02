"""Process isolation for the E5/E7 harness, built on bubblewrap (`bwrap`).

Two jails, both with their own user, PID, IPC, UTS, cgroup and network namespaces:

- the scoring jail, for agent-written code that scoring runs (an edited engine, the agent's
  tests): no network at all, a read-only root, and `/home`, `/tmp`, `/run`, `/var/tmp`, `/mnt`
  and `/media` (and the home folder, wherever it is) replaced by empty folders, so host files,
  credentials and sockets (the Docker socket, an SSH or a desktop agent) are out of reach. Only
  the directories the command needs and its Python interpreter are mounted back;
- the agent jail, for the coding agent: a read-only root; the home folder readable (the CLI
  needs its login there) but under a throwaway overlay, so writes there vanish with the jail;
  only the sandbox (and what the caller adds) writable on the host; `/tmp` and `/run` empty
  except the sandbox; and a network namespace with only a loopback interface. The one way out
  is an HTTP CONNECT proxy on the host (`EgressProxy`) that tunnels to an allow list of
  host:port pairs (the model API) and logs every request, allowed or refused. Inside the jail,
  `relay` listens on 127.0.0.1 and forwards each connection to the proxy's Unix socket;
  `HTTPS_PROXY` points the CLI at it.

There is no fallback: when bwrap cannot create the namespaces, `IsolationUnavailable` is raised
and the harness records the case as INCOMPLETE instead of running hostile code unconfined.

    python -I evals/jail.py relay --socket <path> --port <n> -- <command ...>   # inside the jail
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from types import TracebackType

RELAY_PORT = 3128
HIDDEN = ("/home", "/tmp", "/run", "/var/tmp", "/mnt", "/media")
_HEADER_LIMIT = 16384
_NAMESPACES = ("--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL")


class IsolationUnavailable(RuntimeError):
    """bwrap is missing or cannot create the namespaces on this host."""


_PROBE: tuple[str | None, str] | None = None


def bwrap() -> str:
    """The bwrap binary, once a probe has shown it can create every namespace the jails use."""
    global _PROBE
    if _PROBE is None:
        found = shutil.which("bwrap")
        if found is None:
            _PROBE = (None, "bwrap is not installed")
        else:
            home = _home()
            done = subprocess.run(
                [found, *_NAMESPACES, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                 "--overlay-src", home, "--tmp-overlay", home, "true"],
                capture_output=True, text=True, check=False, timeout=60,
            )  # fmt: skip
            ok = done.returncode == 0
            _PROBE = (found if ok else None, "" if ok else done.stderr.strip()[-300:])
    path, reason = _PROBE
    if path is None:
        raise IsolationUnavailable(f"no process isolation on this host: {reason}")
    return path


def available() -> bool:
    try:
        bwrap()
    except IsolationUnavailable:
        return False
    return True


def _home() -> str:
    return os.path.realpath(Path.home())


def _hidden() -> list[str]:
    home = _home()
    paths = [p for p in HIDDEN if os.path.isdir(p)]
    if home != "/" and not any(home == p or home.startswith(p + "/") for p in paths):
        paths.append(home)
    return paths


def _real_dir(path: str | Path) -> list[str]:
    """The path as written and with symlinks resolved, so both spellings exist in the jail."""
    literal = os.path.abspath(path)
    return list(dict.fromkeys([literal, os.path.realpath(literal)]))


def interpreter_paths(venv: str | Path = sys.prefix) -> list[str]:
    """What a virtual environment's Python needs mounted: the environment and the installation
    its `pyvenv.cfg` points at (uv keeps that in the home folder)."""
    paths = _real_dir(venv)
    cfg = Path(venv) / "pyvenv.cfg"
    homes: list[str] = []
    if cfg.is_file():
        for line in cfg.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "home" and value.strip():
                homes.append(str(Path(value.strip()).parent))
    if Path(venv).resolve() == Path(sys.prefix).resolve():
        homes += [sys.base_prefix, sys.base_exec_prefix]
    for home in homes:
        paths += _real_dir(home)
    return list(dict.fromkeys(p for p in paths if os.path.exists(p)))


def _mounts(flag: str, paths: Iterable[str | Path]) -> list[str]:
    args: list[str] = []
    for path in dict.fromkeys(os.path.abspath(p) for p in paths):
        if os.path.exists(path):
            args += [flag, path, path]
    return args


def scoring_command(
    cmd: Sequence[str],
    *,
    cwd: str | Path,
    read_only: Iterable[str | Path] = (),
    writable: Iterable[str | Path] = (),
) -> list[str]:
    """`cmd` in the scoring jail: no network, read-only root, host homes, temp and run folders
    hidden; `read_only` and `writable` are mounted back at the same paths."""
    args = [bwrap(), *_NAMESPACES, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc"]
    for hidden in _hidden():
        args += ["--tmpfs", hidden]
    args += _mounts("--ro-bind", read_only)
    args += _mounts("--bind", writable)
    return [*args, "--chdir", os.path.abspath(cwd), "--", *cmd]


def scoring_env(home: str = "/tmp") -> dict[str, str]:
    """The environment inside the scoring jail: no tokens, no agent socket, a throwaway home."""
    keep = {"LANG", "LC_ALL"}
    env = {k: v for k, v in os.environ.items() if k in keep}
    env.update({"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": home, "TMPDIR": "/tmp",
                "PYTHONDONTWRITEBYTECODE": "1"})  # fmt: skip
    return env


def agent_command(
    cmd: Sequence[str],
    *,
    cwd: str | Path,
    writable: Iterable[str | Path],
    socket_path: str | Path,
    port: int = RELAY_PORT,
    read_only: Iterable[str | Path] = (),
) -> list[str]:
    """`cmd` in the agent jail: a read-only root, the home folder under a throwaway overlay,
    `/tmp` and `/run` empty, `writable` mounted back read-write and `read_only` and the socket's
    folder read-only (a socket on a read-only mount still accepts connections, but cannot be
    removed or replaced), and no network except the relay to the egress proxy at `socket_path`."""
    home = _home()
    args = [bwrap(), *_NAMESPACES, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--overlay-src", home, "--tmp-overlay", home,
            "--tmpfs", "/tmp", "--tmpfs", "/run"]  # fmt: skip
    if os.path.isdir("/var/tmp"):
        args += ["--tmpfs", "/var/tmp"]
    args += _mounts("--bind", writable)
    args += _mounts("--ro-bind", [*read_only, Path(socket_path).parent])
    relay = [sys.executable, "-I", str(Path(__file__).resolve()), "relay",
             "--socket", str(socket_path), "--port", str(port), "--"]  # fmt: skip
    return [*args, "--chdir", os.path.abspath(cwd), "--", *relay, *cmd]


def proxy_env(port: int = RELAY_PORT) -> dict[str, str]:
    """Environment that sends every HTTP(S) client in the agent jail through the relay."""
    url = f"http://127.0.0.1:{port}"
    env = {name: url for name in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")}
    env.update({"NO_PROXY": "", "no_proxy": "", "TMPDIR": "/tmp"})
    return env


# ---- host side: the allow-listed CONNECT proxy --------------------------------------------------


def _pipe(src: socket.socket, dst: socket.socket) -> None:
    with contextlib.suppress(OSError):
        while chunk := src.recv(65536):
            dst.sendall(chunk)
    with contextlib.suppress(OSError):
        dst.shutdown(socket.SHUT_WR)


def _splice(a: socket.socket, b: socket.socket) -> None:
    other = threading.Thread(target=_pipe, args=(b, a), daemon=True)
    other.start()
    _pipe(a, b)
    other.join()


def _read_head(conn: socket.socket, timeout: float = 15.0) -> bytes:
    """The request line and headers, or what arrived before `timeout` seconds passed: a client
    that never finishes its request cannot hold a proxy thread."""
    head = b""
    deadline = time.monotonic() + timeout
    with contextlib.suppress(OSError):
        while b"\r\n\r\n" not in head and len(head) < _HEADER_LIMIT:
            left = deadline - time.monotonic()
            if left <= 0:
                break
            conn.settimeout(left)
            chunk = conn.recv(4096)
            if not chunk:
                break
            head += chunk
    conn.settimeout(None)
    return head


class EgressProxy:
    """A CONNECT proxy on a Unix socket that only tunnels to `allow` (host, port) pairs and
    appends one JSON line per request to `log`."""

    def __init__(
        self,
        socket_path: str | Path,
        allow: Iterable[tuple[str, int]],
        log: str | Path,
        header_timeout: float = 15.0,
    ) -> None:
        self.socket_path = Path(socket_path)
        self.allow = frozenset((host.lower(), int(port)) for host, port in allow)
        self.log = Path(log)
        self.header_timeout = header_timeout
        self._lock = threading.Lock()
        proxy = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                proxy._handle(self.request)

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

        self._server_class = Server
        self._handler = Handler
        self._server: socketserver.UnixStreamServer | None = None

    def _record(self, method: str, target: str, allowed: bool, note: str = "") -> None:
        entry = {"t": round(time.time(), 3), "method": method, "target": target,
                 "allowed": allowed, "note": note}  # fmt: skip
        with self._lock, self.log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")

    def _handle(self, conn: socket.socket) -> None:
        head = _read_head(conn, self.header_timeout)
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        method, _, rest = line.partition(" ")
        target = rest.rsplit(" ", 1)[0] if " " in rest else rest
        host, _, port_text = target.rpartition(":")
        host = host.strip("[]").lower()
        complete = b"\r\n\r\n" in head
        allowed = (
            complete
            and method == "CONNECT"
            and port_text.isdigit()
            and (host, int(port_text)) in self.allow
        )
        if not allowed:
            self._record(method or "?", target[:200], False, "" if complete else "incomplete")
            with contextlib.suppress(OSError):
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            return
        try:
            upstream = socket.create_connection((host, int(port_text)), timeout=30)
        except OSError as exc:
            self._record(method, target, True, f"connect failed: {type(exc).__name__}")
            conn.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            return
        self._record(method, target, True)
        upstream.settimeout(None)
        with upstream:
            conn.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            _splice(conn, upstream)

    def __enter__(self) -> EgressProxy:
        self.socket_path.unlink(missing_ok=True)
        self.log.touch()
        self._server = self._server_class(str(self.socket_path), self._handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        self.socket_path.unlink(missing_ok=True)

    def entries(self) -> list[dict[str, object]]:
        if not self.log.exists():
            return []
        lines = self.log.read_text(encoding="utf-8").splitlines()
        return [json.loads(x) for x in lines if x.strip()]


# ---- jail side: the loopback relay ------------------------------------------------------------


def _relay_loop(listener: socket.socket, socket_path: str) -> None:
    while True:
        conn, _ = listener.accept()

        def forward(client: socket.socket = conn) -> None:
            with client, socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as upstream:
                try:
                    upstream.connect(socket_path)
                except OSError:
                    return
                _splice(client, upstream)

        threading.Thread(target=forward, daemon=True).start()


def relay_main(argv: Sequence[str]) -> int:
    parser = argparse.ArgumentParser(prog="jail.py relay")
    parser.add_argument("--socket", required=True)
    parser.add_argument("--port", type=int, default=RELAY_PORT)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    command = args.command[1:] if args.command[:1] == ["--"] else args.command
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", args.port))
    listener.listen(64)
    threading.Thread(target=_relay_loop, args=(listener, args.socket), daemon=True).start()
    return subprocess.run(command, check=False).returncode


def run_scoring(
    cmd: Sequence[str],
    *,
    cwd: str | Path,
    read_only: Iterable[str | Path] = (),
    writable: Iterable[str | Path] = (),
    input: str | None = None,
    timeout: int = 900,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `cmd` in the scoring jail and capture its output."""
    return subprocess.run(
        scoring_command(cmd, cwd=cwd, read_only=read_only, writable=writable),
        input=input, capture_output=True, text=True, check=False, timeout=timeout,
        env=dict(env) if env is not None else scoring_env(),
    )  # fmt: skip


if __name__ == "__main__":
    if sys.argv[1:2] == ["relay"]:
        sys.exit(relay_main(sys.argv[2:]))
    sys.exit("usage: jail.py relay --socket <path> --port <n> -- <command ...>")
