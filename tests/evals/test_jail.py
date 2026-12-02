"""The E5/E7 jails: enforced where bubblewrap works, and refused (never unconfined) where not."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from evals import jail


@pytest.fixture
def echo_server() -> Iterator[int]:
    """A TCP server on the host's loopback that answers `hello:<what it got>`."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()

    def serve() -> None:
        while True:
            try:
                conn, _ = server.accept()
            except OSError:
                return
            with conn:
                conn.sendall(b"hello:" + conn.recv(100))

    threading.Thread(target=serve, daemon=True).start()
    yield int(server.getsockname()[1])
    server.close()


def test_without_isolation_nothing_runs(monkeypatch: Any) -> None:
    monkeypatch.setattr(jail, "_PROBE", (None, "bwrap is not installed"))
    assert not jail.available()
    with pytest.raises(jail.IsolationUnavailable):
        jail.run_scoring(["true"], cwd="/")
    with pytest.raises(jail.IsolationUnavailable):
        jail.agent_command(["true"], cwd="/", writable=[], socket_path="/tmp/x.sock")


_PROBE_SCRIPT = """
import json, os, socket, sys
port, secret, home = int(sys.argv[1]), sys.argv[2], sys.argv[3]
def reach(addr):
    try:
        socket.create_connection(addr, timeout=3).close()
        return "reached"
    except OSError:
        return "blocked"
print("loopback", reach(("127.0.0.1", port)))
print("internet", reach(("1.1.1.1", 443)))
print("secret", "visible" if os.path.exists(secret) else "hidden")
print("home", json.dumps(sorted(os.listdir(home)) if os.path.isdir(home) else []))
print("run", json.dumps(sorted(os.listdir("/run"))))
for name in ("GH_TOKEN", "ANTHROPIC_API_KEY"):
    print(name, "set" if name in os.environ else "unset")
try:
    open("/usr/e5e7-written", "w")
    print("root", "writable")
except OSError:
    print("root", "read-only")
"""


def test_scoring_jail_has_no_network_and_no_host_files(
    tmp_path: Path, echo_server: int, monkeypatch: Any
) -> None:
    secret = tmp_path / "secret.txt"
    secret.write_text("token", encoding="utf-8")
    monkeypatch.setenv("GH_TOKEN", "secret-gh")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-key")
    home = os.path.realpath(Path.home())
    cmd = [sys.executable, "-I", "-c", _PROBE_SCRIPT, str(echo_server), str(secret), home]
    if not jail.available():
        with pytest.raises(jail.IsolationUnavailable):
            jail.run_scoring(cmd, cwd="/", read_only=jail.interpreter_paths())
        return
    done = jail.run_scoring(cmd, cwd="/", read_only=jail.interpreter_paths())
    assert done.returncode == 0, done.stderr
    seen = dict(line.split(" ", 1) for line in done.stdout.splitlines())
    assert seen["loopback"] == "blocked" and seen["internet"] == "blocked"
    assert seen["secret"] == "hidden"
    assert seen["GH_TOKEN"] == "unset" and seen["ANTHROPIC_API_KEY"] == "unset"
    assert json.loads(seen["run"]) == []
    assert seen["root"] == "read-only"
    # The home folder holds only the mount points of the interpreter, nothing else.
    needed = {
        Path(p).relative_to(home).parts[0]
        for p in jail.interpreter_paths()
        if p.startswith(home + "/")
    }
    assert set(json.loads(seen["home"])) <= needed


_AGENT_SCRIPT = """
import json, os, socket, sys
port = int(sys.argv[1])
def direct():
    try:
        socket.create_connection(("127.0.0.1", port), timeout=3).close()
        return "reached"
    except OSError:
        return "blocked"
def connect(target):
    proxy = os.environ["HTTPS_PROXY"].rsplit(":", 1)
    s = socket.create_connection((proxy[0].split("//")[1], int(proxy[1])), timeout=5)
    s.sendall(f"CONNECT {target} HTTP/1.1\\r\\nHost: {target}\\r\\n\\r\\n".encode())
    head = s.recv(200).split(b"\\r\\n")[0].decode()
    return s, head
print("direct", direct())
s, head = connect(f"127.0.0.1:{port}")
s.sendall(b"ping")
print("allowed", head, s.recv(100).decode())
_, head = connect("example.com:443")
print("refused", head)
print("tmp", json.dumps(sorted(os.listdir("/tmp"))))
"""


def test_agent_jail_reaches_only_the_allow_list_through_the_proxy(
    tmp_path: Path, echo_server: int
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    socket_dir = Path(tempfile.mkdtemp(prefix="e5e7-test-", dir="/tmp"))
    sock = socket_dir / "egress.sock"
    cmd = [sys.executable, "-c", _AGENT_SCRIPT, str(echo_server)]
    if not jail.available():
        with pytest.raises(jail.IsolationUnavailable):
            jail.agent_command(cmd, cwd=work, writable=[work], socket_path=sock)
        return
    try:
        command = jail.agent_command(cmd, cwd=work, writable=[work], socket_path=sock)
        with jail.EgressProxy(sock, [("127.0.0.1", echo_server)], work / "egress.jsonl") as proxy:
            done = subprocess.run(
                command, capture_output=True, text=True, timeout=60,
                env={**os.environ, **jail.proxy_env()},
            )  # fmt: skip
            entries = proxy.entries()
    finally:
        sock.unlink(missing_ok=True)
        socket_dir.rmdir()
    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert "direct blocked" in lines
    assert "allowed HTTP/1.1 200 Connection established hello:ping" in lines
    assert "refused HTTP/1.1 403 Forbidden" in lines
    # Only the proxy's socket folder and the sandbox's own folder are in the jail's /tmp.
    tmp_line = next(line for line in lines if line.startswith("tmp "))
    expected = {socket_dir.name}
    if work.resolve().is_relative_to("/tmp"):
        expected.add(work.resolve().relative_to("/tmp").parts[0])
    assert set(json.loads(tmp_line[4:])) <= expected
    assert [(e["target"], e["allowed"]) for e in entries] == [
        (f"127.0.0.1:{echo_server}", True),
        ("example.com:443", False),
    ]


def test_a_request_that_never_finishes_does_not_hold_the_proxy(tmp_path: Path) -> None:
    socket_dir = Path(tempfile.mkdtemp(prefix="e5e7-test-", dir="/tmp"))
    sock = socket_dir / "egress.sock"
    log = tmp_path / "egress.jsonl"
    try:
        with jail.EgressProxy(sock, [("api.example", 443)], log, header_timeout=0.5) as proxy:
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.settimeout(10)
            client.connect(str(sock))
            client.sendall(b"CONNECT api.example:443 HTTP/1.1\r\n")  # never finished
            reply = client.recv(100)
            client.close()
            entries = proxy.entries()
    finally:
        sock.unlink(missing_ok=True)
        socket_dir.rmdir()
    assert reply.startswith(b"HTTP/1.1 403")
    assert entries[0]["allowed"] is False and entries[0]["note"] == "incomplete"
