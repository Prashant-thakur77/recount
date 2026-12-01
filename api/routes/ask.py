"""POST /api/ask: a question about one household's allotment, answered from cited lines.

The route stores nothing and changes nothing. It runs the calculator and asks an LLM to explain
the result; the answer is checked in code (api/ask.py) before it is returned. Without an
ANTHROPIC_API_KEY it says so with a 503 and never makes up an answer.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from functools import cache
from typing import Annotated, Any

import anthropic
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from recount_engine import Household, Options

from api.ask import MAX_QUESTION_CHARS, AskResponse, ask

router = APIRouter()

NOT_CONFIGURED = (
    "Ask Recount is not configured on this deployment: no LLM key is set "
    "(ANTHROPIC_API_KEY). The calculator and its cited lines still work."
)
RATE_LIMITED = "Too many questions in the last minute. Please try again shortly."
ASKS_PER_MINUTE = 10


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    household: Household | None = None
    options: Options = Options()


class _Limiter:
    """At most `limit` questions per rolling minute in this process."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def allow(self) -> bool:
        now = time.monotonic()
        with self._lock:
            while self._times and now - self._times[0] >= 60:
                self._times.popleft()
            if len(self._times) >= self.limit:
                return False
            self._times.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._times.clear()


limiter = _Limiter(ASKS_PER_MINUTE)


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
        503: {"description": "No LLM key is configured; no answer is given"},
    },
)
def ask_route(
    request: AskRequest, client: Annotated[Any | None, Depends(get_client)]
) -> AskResponse | JSONResponse:
    if client is None:
        return JSONResponse(
            status_code=503, content={"status": "not_configured", "message": NOT_CONFIGURED}
        )
    if not limiter.allow():
        return JSONResponse(
            status_code=429, content={"status": "rate_limited", "message": RATE_LIMITED}
        )
    return ask(request.question, request.household, request.options, client)
