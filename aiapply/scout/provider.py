"""Model provider interface for the Scout loop.

``run_scout`` depends only on ``ModelProvider.create(request) -> Response``,
where ``request`` holds keyword arguments for the OpenAI Responses API and the
result is the installed SDK's ``openai.types.responses.Response``.

* ``OpenAIResponsesProvider`` makes the real, paid call with ``max_retries=0``,
  so every request that is sent is exactly one request the budget accounted for.
* ``ScriptedProvider`` is an offline test double. It returns predefined SDK
  ``Response`` objects. Runs that use it are labelled SCRIPTED and are not
  evidence of a model decision.
"""

from __future__ import annotations

import itertools
import json
import os
from typing import Any, Protocol

from openai.types.responses import Response


class ProviderError(RuntimeError):
    """The provider call failed. ``possibly_billed`` is True unless the request was certainly never sent."""

    def __init__(self, message: str, *, possibly_billed: bool) -> None:
        super().__init__(message)
        self.possibly_billed = possibly_billed


class ModelProvider(Protocol):
    mode: str  # "live" or "scripted"

    def create(self, request: dict[str, Any]) -> Response: ...


class OpenAIResponsesProvider:
    mode = "live"

    def __init__(self, *, timeout_seconds: float = 90.0) -> None:
        if not os.environ.get("OPENAI_API_KEY"):
            raise ProviderError("OPENAI_API_KEY is not set in the environment", possibly_billed=False)
        from openai import OpenAI

        # max_retries=0: the SDK default (2) would send unaccounted extra attempts.
        self._client = OpenAI(max_retries=0, timeout=timeout_seconds)

    def create(self, request: dict[str, Any]) -> Response:
        import openai

        try:
            return self._client.responses.create(**request)
        except openai.APIStatusError as exc:  # the server answered with an error status
            raise ProviderError(f"{type(exc).__name__} (HTTP {exc.status_code}): {_short(exc)}", possibly_billed=True) from None
        except openai.APIError as exc:  # timeout, connection failure, or a malformed response
            raise ProviderError(f"{type(exc).__name__}: {_short(exc)}", possibly_billed=True) from None


def _short(exc: Exception, limit: int = 300) -> str:
    text = str(exc).replace("\n", " ")
    return text[:limit]


# --- scripted test double ----------------------------------------------------

_DEFAULT_USAGE = {"input_tokens": 1000, "output_tokens": 100}


def scripted_response(step: dict[str, Any], index: int) -> Response:
    """Build a real SDK Response from one script step.

    Step forms: {"call": name, "arguments": {...}} | {"calls": [ {call...}, ... ]}
    | {"text": "..."} (no tool call) | optional "usage": {"input_tokens", "output_tokens"} or null.
    """
    output: list[dict[str, Any]] = []
    calls = step.get("calls") or ([step] if "call" in step else [])
    for n, call in enumerate(calls):
        args = call.get("arguments", {})
        output.append({
            "type": "function_call",
            "id": f"fc_scripted_{index}_{n}",
            "call_id": f"call_scripted_{index}_{n}",
            "name": call["call"],
            "arguments": args if isinstance(args, str) else json.dumps(args),
            "status": "completed",
        })
    if "text" in step:
        output.append({
            "type": "message", "id": f"msg_scripted_{index}", "role": "assistant", "status": "completed",
            "content": [{"type": "output_text", "text": step["text"], "annotations": []}],
        })
    usage = step.get("usage", _DEFAULT_USAGE)
    payload: dict[str, Any] = {
        "id": f"resp_scripted_{index}", "object": "response", "created_at": 0, "model": "scripted",
        "status": step.get("status", "completed"), "output": output, "parallel_tool_calls": False,
        "tool_choice": "required", "tools": [],
    }
    if step.get("incomplete_reason"):
        payload["incomplete_details"] = {"reason": step["incomplete_reason"]}
    if usage is not None:
        payload["usage"] = {
            "input_tokens": usage["input_tokens"], "output_tokens": usage["output_tokens"],
            "total_tokens": usage["input_tokens"] + usage["output_tokens"],
            "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        }
    return Response.model_validate(payload)


class ScriptedProvider:
    """Returns scripted responses in order; records every request it receives."""

    mode = "scripted"

    def __init__(self, steps: list[dict[str, Any]]) -> None:
        self._steps = list(steps)
        self._counter = itertools.count(1)
        self.requests: list[dict[str, Any]] = []

    def create(self, request: dict[str, Any]) -> Response:
        self.requests.append(json.loads(json.dumps(request)))
        index = next(self._counter)
        if index > len(self._steps):
            raise ProviderError("script exhausted", possibly_billed=False)
        step = self._steps[index - 1]
        expected = {"scout": "Opportunity Scout", "preparer": "Application Preparer",
                    "judge": "independent claim reviewer",
                    "comparison": "compare two application document pairs"}.get(step.get("agent", ""))
        if expected and expected not in request.get("instructions", "")[:80]:
            raise ProviderError(f"script step {index} is for the {step['agent']} but the request came from another agent",
                                possibly_billed=False)
        if "raise" in step:
            raise ProviderError(step["raise"], possibly_billed=step.get("possibly_billed", True))
        if callable(step.get("text_from_request")):  # a scripted output that quotes the request's own documents
            step = {**{k: v for k, v in step.items() if k != "text_from_request"},
                    "text": step["text_from_request"](request)}
        return scripted_response(step, index)
