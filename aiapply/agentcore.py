"""Shared plumbing for the agent loops: one budgeted model call and a shared step counter.

This module never decides which tool an agent uses. The decision stays visible
in each agent's own loop (``run_scout`` and ``run_preparer``). ``call_model``
only does the following:

* preflight: estimate the worst-case cost and refuse if it would exceed the shared budget;
* send exactly one request (SDK retries are disabled in the provider);
* record the cost from usage, or charge the upper bound as *uncertain* when
  the request may have been billed but usage is unknown.

The cost entry records the requested model separately from the API-reported
``response.model``, plus cached input tokens when the API supplies them. A
value that is missing stays ``None`` (unknown) rather than being set to zero.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aiapply.scout.budget import Budget, BudgetError, InputAnchor, estimate_request
from aiapply.scout.provider import ModelProvider, ProviderError


@dataclass
class StepCounter:
    """Model steps shared by every agent in one workflow run."""

    max_total: int
    used: int = 0

    def take(self) -> bool:
        if self.used >= self.max_total:
            return False
        self.used += 1
        return True


@dataclass
class ClarificationLedger:
    """Optional candidate clarifications: at most one per candidate and posting.

    Revised policy (M4 workspace; previously at most one per workflow run). One ledger serves one
    candidate's run and is shared by both agents. ``asked`` maps posting IDs to questions already
    asked in this run or recorded earlier for the same candidate (job history)."""

    max_per_posting: int = 1
    asked: dict[str, int] = field(default_factory=dict)

    def take(self, posting_id: str) -> bool:
        if self.asked.get(posting_id, 0) >= self.max_per_posting:
            return False
        self.asked[posting_id] = self.asked.get(posting_id, 0) + 1
        return True

    @property
    def used(self) -> int:
        return sum(self.asked.values())


@dataclass
class ModelTurn:
    response: Any | None  # openai.types.responses.Response when the turn may continue
    stop_reason: str | None  # set when the agent must stop
    detail: str
    cost: dict[str, Any]


def call_model(provider: ModelProvider, budget: Budget, request: dict[str, Any],
               anchor: InputAnchor | None = None) -> ModelTurn:
    """``anchor`` (one per agent session) holds the exact input-token count of that session's previous request, so
    the preflight ceiling re-bounds only new or changed items (``estimate_request``)."""
    requested_model = request["model"]
    try:
        estimate = estimate_request(request, anchor)
    except BudgetError as exc:
        return ModelTurn(None, "budget_config_error", str(exc), {})
    if not budget.authorize(estimate):
        detail = getattr(budget, "refusal", "") or (f"request needs up to ${estimate.usd_upper:.4f}; "
                                                     f"${budget.remaining_usd:.4f} remains")
        reason = "paid_disabled" if "switched off" in detail else "budget_exhausted"
        return ModelTurn(None, reason, detail, {})

    try:
        response = provider.create(request)
    except ProviderError as exc:
        if exc.possibly_billed:
            budget.record_uncertain(estimate, str(exc))
        elif hasattr(budget, "release"):
            budget.release(estimate, str(exc))  # certainly never sent: free the ledger reservation
        cost = {"status": "uncertain" if exc.possibly_billed else "not_sent",
                "preflight_upper_bound_usd": round(estimate.usd_upper, 6), "requested_model": requested_model}
        return ModelTurn(None, "provider_error", str(exc), cost)
    except BaseException as exc:  # INC-019: the run is being stopped while a request may be in flight
        try:  # never claim it wasn't sent: its charge is recorded as uncertain (at most the reserved upper bound)
            budget.record_uncertain(estimate, f"interrupted during the request ({type(exc).__name__})")
        except Exception:  # noqa: BLE001
            pass
        raise

    cost: dict[str, Any] = {
        "requested_model": requested_model,
        "api_reported_model": getattr(response, "model", None),
        "preflight_upper_bound_usd": round(estimate.usd_upper, 6),
        "preflight_input_tokens_upper": estimate.input_tokens_upper,
        "preflight_method": estimate.method,
    }
    usage = response.usage
    if anchor is not None:
        anchor.record(request, getattr(usage, "input_tokens", None) if usage is not None else None)
    if usage is None:
        budget.record_uncertain(estimate, "response carried no usage")
        cost.update(status="uncertain", usd=None, input_tokens=None, cached_input_tokens=None, output_tokens=None)
        return ModelTurn(response, "usage_unknown", "response had no usage; cost uncertain, stopping", cost)

    details = getattr(usage, "input_tokens_details", None)
    out_details = getattr(usage, "output_tokens_details", None)
    usd = budget.record_usage(requested_model, usage, estimate)
    cost.update(
        status="known", usd=round(usd, 6), input_tokens=usage.input_tokens,
        cached_input_tokens=getattr(details, "cached_tokens", None) if details is not None else None,
        output_tokens=usage.output_tokens,
        reasoning_tokens=getattr(out_details, "reasoning_tokens", None) if out_details is not None else None,
    )
    return ModelTurn(response, None, "", cost)


def tool_set(agent: str, instructions: str, tools: list[dict[str, Any]] | None,
             output_schema: dict[str, Any] | None = None) -> tuple[str, dict[str, Any]]:
    """A stable ID for exactly what a model was offered: instructions + tool definitions (+ output schema)."""
    body = json.dumps({"instructions": instructions, "tools": tools, "output_schema": output_schema},
                      sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:12]
    return f"{agent}-{digest}", {"agent": agent, "tool_names": [t["name"] for t in tools or []], "sha256": digest,
                                 "instructions": instructions, "definitions": tools, "output_schema": output_schema}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
