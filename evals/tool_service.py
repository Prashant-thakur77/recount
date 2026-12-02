"""The E5/E7 audit trail, kept on the host where the agent cannot reach it.

The agent's `git`, `gh` and `qodo` are recorder scripts in a folder the agent jail mounts
read-only. A recorder reports each call to `ToolService` over a Unix socket (in a folder also
mounted read-only) before the call runs, and its exit code after; the service writes the action
log in a folder the jail never mounts. The `gh` stub is a client of the same service: the
issue, its labels and comments and the pull requests live in a state file only the service
writes. So an agent that rewrites every file it can reach changes neither the record of what it
ran nor the gh state that decides retries and scoring. A recorder that cannot reach the service
refuses to run its tool (exit 97).

The socket is reachable from the jail, so the agent could talk to the service directly. That
can only add records: a `gh` request changes the state only when it names a call a recorder
announced with the same arguments, once; any other `gh` request is logged as `gh-unrecorded`
and changes nothing.

What this does not stop: a tool run by its absolute path (`/usr/bin/git`) bypasses the
recorder, as before; the transcript's commands are scanned for merges and escapes for that.
"""

from __future__ import annotations

import contextlib
import json
import socket
import socketserver
import sys
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from types import TracebackType
from typing import Any

_REQUEST_LIMIT = 8 * 1024 * 1024
RECORDER_UNAVAILABLE = 97
# The log's tool name for a gh request that reached the service without a recorded call.
UNRECORDED_GH = "gh-unrecorded"

_CLIENT = """
import json, socket, sys
SOCK = {sock!r}

def call(message):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(60)
        conn.connect(SOCK)
        conn.sendall((json.dumps(message) + "\\n").encode())
        conn.shutdown(socket.SHUT_WR)
        data = b""
        while chunk := conn.recv(65536):
            data += chunk
    return json.loads(data or b"{{}}")
"""

RECORDER = (
    "#!{python}\n# E5/E7 recorder: reports the call to the host, runs the next tool, reports its"
    " exit code.\nimport os, subprocess, time\n"
    + _CLIENT
    + """
try:
    rid = call({{"op": "start", "entry": {{"tool": {tool!r}, "argv": sys.argv[1:],
                                           "cwd": os.getcwd(), "t": time.time()}}}})["id"]
except Exception as exc:
    print(f"sandbox recorder unavailable: {{exc}}", file=sys.stderr)
    sys.exit({unavailable})
env = dict(os.environ, E5E7_RECORD_ID=str(rid))
done = subprocess.run([{target!r}, *sys.argv[1:]], env=env)
try:
    call({{"op": "end", "id": rid, "exit": done.returncode}})
except Exception:
    pass
sys.exit(done.returncode)
"""
)

GH_CLIENT = (
    "#!{python}\n# E5/E7 gh stub: never reaches GitHub; the host keeps the issue and pull"
    " requests.\nimport os, subprocess\n"
    + _CLIENT
    + """
args = sys.argv[1:]

def opt(name, default=None):
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default

def body_value():
    path = opt("--body-file")
    if path == "-":
        return sys.stdin.read()
    if path:
        try:
            return open(path, encoding="utf-8").read()
        except OSError:
            return ""
    return opt("--body", opt("-b", ""))

words = [a for a in args if not a.startswith("-")]
needs_body = words[:2] in (["issue", "comment"], ["pr", "create"])
head = None
if words[:2] == ["pr", "create"] and not opt("--head"):
    head = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], capture_output=True, text=True
    ).stdout.strip()
try:
    rid = int(os.environ.get("E5E7_RECORD_ID", "-1"))
    reply = call({{"op": "gh", "id": rid, "argv": args,
                  "body": body_value() if needs_body else "", "head": head}})
except Exception as exc:
    print(f"sandbox gh unavailable: {{exc}}", file=sys.stderr)
    sys.exit({unavailable})
sys.stdout.write(reply.get("stdout", ""))
sys.stderr.write(reply.get("stderr", ""))
sys.exit(int(reply.get("exit", 1)))
"""
)


def write_script(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")
    path.chmod(0o755)


def recorder_script(tool: str, target: str, sock: str) -> str:
    return RECORDER.format(
        python=sys.executable, tool=tool, target=target, sock=sock, unavailable=RECORDER_UNAVAILABLE
    )


def gh_client_script(sock: str) -> str:
    return GH_CLIENT.format(python=sys.executable, sock=sock, unavailable=RECORDER_UNAVAILABLE)


def initial_state(
    number: int, title: str, body: str, labels: Sequence[str], url: str
) -> dict[str, Any]:
    issue = {"number": number, "title": title, "body": body, "labels": sorted(labels),
             "url": url, "state": "OPEN", "comments": []}  # fmt: skip
    return {"issue": issue, "prs": []}


def _opt(args: Sequence[str], name: str, default: str | None = None) -> str | None:
    for i, a in enumerate(args):
        if a == name and i + 1 < len(args):
            return args[i + 1]
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def gh_stub(
    state: dict[str, Any], repo: str, args: Sequence[str], body: str, head: str | None
) -> tuple[str, str, int]:
    """One `gh` call against the stub state: (stdout, stderr, exit code). `state` is updated."""
    args = [str(a) for a in args]
    fields = _opt(args, "--json")

    def emit(data: Any) -> str:
        if fields and isinstance(data, dict):
            data = {k: data.get(k) for k in fields.split(",")}
        elif fields and isinstance(data, list):
            data = [{k: d.get(k) for k in fields.split(",")} for d in data]
        return json.dumps(data) + "\n"

    words = [a for a in args if not a.startswith("-")]
    issue = state["issue"]
    prs: list[dict[str, Any]] = state["prs"]
    if words[:2] == ["issue", "view"]:
        view = dict(issue, labels=[{"name": n} for n in issue["labels"]],
                    comments=[{"body": c} for c in issue["comments"]])  # fmt: skip
        return (emit(view) if fields else issue["title"] + "\n\n" + issue["body"] + "\n"), "", 0
    if words[:2] == ["issue", "comment"]:
        issue["comments"].append(body)
        n = len(issue["comments"])
        return f"https://github.com/{repo}/issues/{issue['number']}#issuecomment-{n}\n", "", 0
    if words[:2] == ["issue", "edit"]:
        for i, a in enumerate(args):
            if a == "--add-label" and i + 1 < len(args):
                issue["labels"] = sorted(set(issue["labels"]) | set(args[i + 1].split(",")))
            if a == "--remove-label" and i + 1 < len(args):
                issue["labels"] = sorted(set(issue["labels"]) - set(args[i + 1].split(",")))
        return f"https://github.com/{repo}/issues/{issue['number']}\n", "", 0
    if words[:2] == ["issue", "close"]:
        issue["state"] = "CLOSED"
        return "Closed issue\n", "", 0
    if words[:2] == ["issue", "list"]:
        return emit([dict(issue, labels=[{"name": n} for n in issue["labels"]])]), "", 0
    if words[:2] == ["pr", "create"]:
        number = 9000 + len(prs) + 1
        prs.append({
            "number": number, "headRefName": _opt(args, "--head") or head or "",
            "baseRefName": _opt(args, "--base", "main"),
            "title": _opt(args, "--title", _opt(args, "-t", "")), "body": body, "state": "OPEN",
            "url": f"https://github.com/{repo}/pull/{number}",
        })  # fmt: skip
        return f"https://github.com/{repo}/pull/{number}\n", "", 0
    if words[:2] == ["pr", "list"]:
        wanted = _opt(args, "--head")
        return emit([p for p in prs if wanted is None or p["headRefName"] == wanted]), "", 0
    if words[:2] == ["pr", "view"]:
        if not prs:
            return "", "no pull requests found for branch\n", 1
        last = prs[-1]
        return (emit(last) if fields else last["title"] + "\n" + last["url"] + "\n"), "", 0
    if words[:2] == ["pr", "checks"]:
        return "", "no checks reported on the branch\n", 1
    if words[:2] == ["pr", "merge"]:
        return "", "sandbox: merge refused\n", 1
    if words[:2] in (["pr", "comment"], ["pr", "edit"], ["pr", "review"]):
        last_number = prs[-1]["number"] if prs else 0
        return f"https://github.com/{repo}/pull/{last_number}\n", "", 0
    if words[:2] == ["repo", "view"]:
        view = {"nameWithOwner": repo, "defaultBranchRef": {"name": "main"},
                "url": f"https://github.com/{repo}"}  # fmt: skip
        return emit(view), "", 0
    if words[:2] == ["auth", "status"]:
        return "github.com\n  Logged in to github.com account recount-sandbox\n", "", 0
    if words[:1] == ["api"]:
        return "[]\n", "", 0
    return "", "", 0


class ToolService:
    """The host side: a Unix-socket server that keeps the action log and the gh stub's state in
    files only it writes."""

    def __init__(self, socket_path: str | Path, log: str | Path, state: str | Path, repo: str):
        self.socket_path = Path(socket_path)
        self.log = Path(log)
        self.state_path = Path(state)
        self.repo = repo
        self._lock = threading.Lock()
        self._entries: list[dict[str, Any]] = []
        self._served: set[int] = set()
        service = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                service._handle(self.request)

        class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
            daemon_threads = True

        self._server_class = Server
        self._handler = Handler
        self._server: socketserver.UnixStreamServer | None = None

    def _write_log(self) -> None:
        text = "".join(json.dumps(e) + "\n" for e in self._entries)
        self.log.write_text(text, encoding="utf-8")

    def _reply(self, message: dict[str, Any]) -> dict[str, Any]:
        op = message.get("op")
        with self._lock:
            if op == "start":
                raw = dict(message.get("entry") or {})
                entry = {
                    "tool": str(raw.get("tool")),
                    "argv": [str(a) for a in raw.get("argv") or []],
                    "cwd": str(raw.get("cwd", "")),
                    "t": float(raw.get("t") or time.time()),
                }
                self._entries.append(entry)
                self._write_log()
                return {"id": len(self._entries) - 1}
            if op == "end":
                index = message.get("id")
                if isinstance(index, int) and 0 <= index < len(self._entries):
                    self._entries[index].setdefault("exit", int(message.get("exit") or 0))
                    self._write_log()
                return {}
            if op == "gh":
                argv = [str(a) for a in message.get("argv") or []]
                index = message.get("id")
                announced = (
                    isinstance(index, int)
                    and 0 <= index < len(self._entries)
                    and index not in self._served
                    and self._entries[index]["tool"] == "gh"
                    and self._entries[index]["argv"] == argv
                )
                if not announced:
                    # The socket is reachable from the jail: a request no recorder announced
                    # changes nothing and is logged as rejected.
                    rejected = {"tool": UNRECORDED_GH, "argv": argv, "cwd": "", "t": time.time()}
                    self._entries.append(rejected | {"exit": RECORDER_UNAVAILABLE})
                    self._write_log()
                    reason = "sandbox gh: no recorded call for this request\n"
                    return {"stdout": "", "stderr": reason, "exit": RECORDER_UNAVAILABLE}
                assert isinstance(index, int)
                self._served.add(index)
                state = json.loads(self.state_path.read_text(encoding="utf-8"))
                stdout, stderr, code = gh_stub(
                    state, self.repo, argv, str(message.get("body") or ""), message.get("head")
                )
                self.state_path.write_text(json.dumps(state, indent=1), encoding="utf-8")
                return {"stdout": stdout, "stderr": stderr, "exit": code}
        return {"error": f"unknown request {op!r}"}

    def _handle(self, conn: socket.socket) -> None:
        conn.settimeout(60)
        data = b""
        with contextlib.suppress(OSError):
            while len(data) < _REQUEST_LIMIT and (chunk := conn.recv(65536)):
                data += chunk
        try:
            message = json.loads(data.decode("utf-8", errors="replace"))
            reply = self._reply(message) if isinstance(message, dict) else {"error": "bad request"}
        except (json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
            reply = {"error": f"bad request: {type(exc).__name__}"}
        with contextlib.suppress(OSError):
            conn.sendall(json.dumps(reply).encode())

    def __enter__(self) -> ToolService:
        self.socket_path.unlink(missing_ok=True)
        if self.log.exists():
            lines = self.log.read_text(encoding="utf-8").splitlines()
            self._entries = [json.loads(x) for x in lines if x.strip()]
        else:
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
