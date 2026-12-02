"""POST /api/ask: a question about one household's allotment, answered from cited lines.

The route stores nothing and changes nothing. It runs the calculator and asks an LLM to explain
the result; the answer is checked in code (api/ask.py) before it is returned. Without an
ANTHROPIC_API_KEY it says so with a 503 and never makes up an answer.

Limits. The counters live in each process's memory, and nothing is shared between processes, so
the deployment's limits are the per-process limits times the number of processes that can serve
at once. The deployment declares that number in RECOUNT_MAX_INSTANCES, and each process takes
its share: ASKS_PER_MINUTE // N questions a minute in all and max(1, ASKS_PER_CALLER_PER_MINUTE
// N) from any one caller. On AWS Lambda every execution environment is its own process, so
infra/ask-limits.sh reserves N concurrent executions for the function (no more environments can
run at once) and sets RECOUNT_MAX_INSTANCES=N. Fail-closed: on Lambda without a valid
RECOUNT_MAX_INSTANCES the route answers 503 and never calls the model. Off Lambda an unset value
means one process (a single uvicorn worker, as in the container image).

What this guarantees, with N environments: no environment starts more than its share in any
rolling minute, so while the same environments serve, at most N x (ASKS_PER_MINUTE // N) <=
ASKS_PER_MINUTE conversations start a minute, and at most N x max(1, ASKS_PER_CALLER_PER_MINUTE
// N) from one caller (5 a minute with the default N=5). What it does not guarantee: Lambda can
replace an environment (after a crash or a timeout, or when it scales in and out again), and a
replacement starts with empty counters, so a minute in which environments are replaced can go
over by the replaced environments' shares. Each conversation is itself capped (api/ask.py: three
calculator calls, four model calls, MAX_OUTPUT_TOKENS output tokens), and the hard ceiling on
spend is the spend limit set on the API key's workspace by the maintainer, not this code.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from functools import cache
from typing import Annotated, Any

import anthropic
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from recount_engine import Household, Options

from api.ask import MAX_QUESTION_CHARS, AskResponse, ask

router = APIRouter()

NOT_CONFIGURED = (
    "Ask Recount is not configured on this deployment: no LLM key is set "
    "(ANTHROPIC_API_KEY). The calculator and its cited lines still work."
)
NO_INSTANCE_CAP = (
    "Ask Recount is not configured on this deployment: it runs on AWS Lambda without a valid "
    "RECOUNT_MAX_INSTANCES (set by infra/ask-limits.sh), so its question limits could not hold. "
    "The calculator and its cited lines still work."
)
RATE_LIMITED = "Too many questions in the last minute. Please try again shortly."
ASKS_PER_MINUTE = 30  # across the deployment and every caller: a ceiling on spend (see above)
ASKS_PER_CALLER_PER_MINUTE = 5  # so one caller cannot use up everyone else's questions
MAX_TRACKED_CALLERS = 10_000
INSTANCES_ENV = "RECOUNT_MAX_INSTANCES"


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    household: Household | None = None
    options: Options = Options()


class _Limiter:
    """Rolling one-minute limits in this process: one for each caller and one for all of them."""

    def __init__(self, total: int, per_caller: int) -> None:
        self.total = total
        self.per_caller = per_caller
        self._all: deque[float] = deque()
        self._callers: dict[str, deque[float]] = {}
        self._swept: float | None = None
        self._lock = threading.Lock()

    @staticmethod
    def _expire(times: deque[float], now: float) -> None:
        while times and now - times[0] >= 60:
            times.popleft()

    def allow(self, caller: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._expire(self._all, now)
            if len(self._all) >= self.total:
                return False  # checked first: a rejected caller is never added to the map
            mine = self._callers.get(caller)
            if mine is not None:
                self._expire(mine, now)
                if len(mine) >= self.per_caller:
                    return False
            if mine is None:
                if len(self._callers) >= MAX_TRACKED_CALLERS:
                    self._sweep(now)
                mine = self._callers.setdefault(caller, deque())
            mine.append(now)
            self._all.append(now)
            return True

    def _sweep(self, now: float) -> None:
        """Forget callers with nothing in the last minute, at most once a minute."""
        if self._swept is not None and now - self._swept < 60:
            return
        self._swept = now
        for name in [n for n, t in self._callers.items() if not t or now - t[-1] >= 60]:
            del self._callers[name]

    def set_limits(self, total: int, per_caller: int) -> None:
        with self._lock:
            self.total = total
            self.per_caller = per_caller

    def reset(self) -> None:
        with self._lock:
            self._all.clear()
            self._callers.clear()
            self._swept = None


limiter = _Limiter(ASKS_PER_MINUTE, ASKS_PER_CALLER_PER_MINUTE)


def max_instances() -> int | None:
    """How many processes can serve /api/ask at once, or None when that is not known.

    Read from RECOUNT_MAX_INSTANCES. Unset off Lambda means one process; unset on Lambda (where
    AWS sets AWS_LAMBDA_FUNCTION_NAME), or a value that is not a whole number from 1 to
    ASKS_PER_MINUTE, is None, and the route then refuses to call the model.
    """
    raw = os.environ.get(INSTANCES_ENV, "").strip()
    if not raw:
        return None if os.environ.get("AWS_LAMBDA_FUNCTION_NAME") else 1
    if not (raw.isascii() and raw.isdigit()):
        return None
    count = int(raw)
    return count if 1 <= count <= ASKS_PER_MINUTE else None


def process_limits(instances: int) -> tuple[int, int]:
    """This process's share of the limits: (questions a minute in all, from one caller)."""
    return ASKS_PER_MINUTE // instances, max(1, ASKS_PER_CALLER_PER_MINUTE // instances)


def caller_of(request: Request) -> str:
    """Who is asking. Behind the Lambda function URL, AWS appends the caller's address as the last
    X-Forwarded-For entry (earlier entries are whatever the client sent, so they are ignored)."""
    forwarded = request.headers.get("x-forwarded-for", "")
    last = forwarded.split(",")[-1].strip()
    if last:
        return last
    return request.client.host if request.client else "unknown"


@cache
def _client(key: str) -> anthropic.Anthropic:
    # No SDK retries: api/ask.py gives each call the time left before its own deadline.
    return anthropic.Anthropic(api_key=key, max_retries=0)


def get_client() -> Any | None:
    """The LLM client, or None when no key is configured. The key comes only from the env."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    return _client(key) if key else None


@router.post(
    "/api/ask",
    response_model=AskResponse,
    summary="Explain one household's allotment from the calculator's cited lines",
    responses={
        429: {"description": "Too many questions in the last minute"},
        503: {
            "description": "No LLM key, or no instance cap on Lambda, is configured; "
            "no answer is given"
        },
    },
)
def ask_route(
    request: AskRequest,
    http: Request,
    client: Annotated[Any | None, Depends(get_client)],
) -> AskResponse | JSONResponse:
    if client is None:
        return JSONResponse(
            status_code=503, content={"status": "not_configured", "message": NOT_CONFIGURED}
        )
    instances = max_instances()
    if instances is None:
        return JSONResponse(
            status_code=503, content={"status": "not_configured", "message": NO_INSTANCE_CAP}
        )
    if request.household is None:
        return ask(request.question, None, request.options, client)  # a decline; no model call
    limiter.set_limits(*process_limits(instances))
    if not limiter.allow(caller_of(http)):
        return JSONResponse(
            status_code=429, content={"status": "rate_limited", "message": RATE_LIMITED}
        )
    return ask(request.question, request.household, request.options, client)
