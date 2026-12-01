"""Cost accounting for live model calls. The budget is enforced here in code, not by the prompt.

Before every request, ``Budget.authorize`` computes a conservative upper bound on
its cost and refuses the request if that bound exceeds the remaining allowance.
The bound covers instructions, the whole accumulated input, tool definitions, and
``max_output_tokens``. After the response, the actual cost is recorded from
``response.usage``. If usage is missing, or the request failed after it may have
reached the API, the full upper bound is recorded as *uncertain* spend and the
run must stop. A failed request is never assumed to cost zero.

Input token upper bound: every token in OpenAI's byte-level BPE vocabularies
covers at least one UTF-8 byte, so a text's token count is at most its byte
length. The request is serialized as JSON, inflated by 10%, and given a fixed
1,024-token margin for message and tool-schema framing. This is a heuristic
ceiling, typically about 3 times the real count for English, not a tokenizer.
Every input token is priced at the uncached rate.
Output: ``max_output_tokens`` (which the SDK documents as including reasoning
tokens) priced at the output rate.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

# Hard ceiling for any single live run across agents, judge, and retries (project rule).
RUN_CEILING_USD = 0.50

# USD per 1M tokens, Standard tier. Verified 2026-11-15 from
# https://developers.openai.com/api/docs/pricing and
# https://developers.openai.com/api/docs/models/gpt-5.4-mini
# Row: "| gpt-5.4-mini | $0.75 | $4.50 | $0.075 |" (input | output | cached input).
#
# gpt-5.6-luna: verified 2026-11-27 from https://developers.openai.com/api/docs/models/gpt-5.6-luna and
# https://developers.openai.com/api/docs/pricing: input $0.20, cached input $0.02, output $1.20 (Standard). The model
# page adds "Cache writes are billed at 1.25x the uncached input token rate" and the pricing page lists a 12h cache
# write at $0.50. Usage does not report cache-write tokens, so uncached input is *charged* at the 1.25x write rate
# ($0.25, conservative) and *reserved* at the 12h write rate ($0.50). Since 2026-12-01 it is the light-discovery Scout
# model (aiapply/scout/light.py::SCOUT_MODEL); the Preparer and Judge stay on gpt-5.4-mini.
#
# gpt-6-luna: verified 2026-12-01 from https://developers.openai.com/api/docs/models/gpt-6-luna and
# https://developers.openai.com/api/docs/pricing: input $0.10, cached input $0.01, cache writes $0.125 ("Cache writes
# are billed at 1.25x the uncached input token rate"), output $0.50 (Standard, <= 272K input). Uncached input is charged
# at the cache-write rate (conservative) and reserved at twice that ($0.25, the >272K long-prompt input rate).
PRICING_USD_PER_MTOK = {
    "gpt-5.4-mini": {"input": 0.75, "cached_input": 0.075, "output": 4.50},
    "gpt-5.6-luna": {"input": 0.20, "cached_input": 0.02, "output": 1.20,
                     "uncached_input_charged": 0.25, "input_reserve": 0.50},
    "gpt-6-luna": {"input": 0.10, "cached_input": 0.01, "output": 0.50,
                   "uncached_input_charged": 0.125, "input_reserve": 0.25},
}
PRICING_SOURCE = {
    "verified_on": "2026-11-15",
    "urls": [
        "https://developers.openai.com/api/docs/pricing",
        "https://developers.openai.com/api/docs/models/gpt-5.4-mini",
    ],
    "tier": "Standard",
    "gpt-5.6-luna": {"verified_on": "2026-11-27",
                     "urls": ["https://developers.openai.com/api/docs/models/gpt-5.6-luna",
                              "https://developers.openai.com/api/docs/pricing"]},
    "gpt-6-luna": {"verified_on": "2026-12-01",
                   "urls": ["https://developers.openai.com/api/docs/models/gpt-6-luna",
                            "https://developers.openai.com/api/docs/pricing"]},
}

_BYTE_INFLATION = 1.10
_FRAMING_MARGIN_TOKENS = 1024


class BudgetError(RuntimeError):
    pass


def rates_for(model: str) -> dict[str, float]:
    try:
        return PRICING_USD_PER_MTOK[model]
    except KeyError:
        raise BudgetError(f"no verified pricing for model {model!r}; refusing to make a live call") from None


@dataclass(frozen=True)
class Estimate:
    input_tokens_upper: int
    output_tokens_upper: int
    usd_upper: float
    method: str = "byte_bound"  # or "anchored" when the previous reported count gave the tighter ceiling


_ITEM_MARGIN_TOKENS = 64  # per new or changed input item (role and boundary formatting)


def _bytes(obj) -> int:
    return len(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))


def _hash(obj) -> str:
    import hashlib
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


@dataclass
class InputAnchor:
    """The exact input-token count the API reported for an earlier request of the same agent session.

    Used only when the next request has the same model, instructions, tools, and output schema; then its input is
    bounded by that reported count plus the byte-bound of every input item that is new or changed (position by
    position; an insertion re-bounds everything after it), plus per-item and framing margins. It is a ceiling
    under two assumptions that the API does not document as guarantees: (1) tokenization of an unchanged item is
    deterministic across requests, and (2) items are tokenized independently, so replacing or shortening one item
    never adds tokens to another. Anything else (a different model, instructions, tools or schema; missing usage; a
    new session, including after a restart) falls back to the full byte bound, which holds without those
    assumptions because every token covers at least one byte. The smaller of the two ceilings is reserved and the
    trace records which one (``preflight_method``). Output is always reserved at ``max_output_tokens``, reasoning
    included; a response cut off at that cap stops the agent without acting on it."""

    key: str = ""
    items: list[str] = field(default_factory=list)
    input_tokens: int = 0

    @staticmethod
    def key_of(request: dict) -> str:
        return _hash({k: request.get(k) for k in ("model", "instructions", "tools", "text")})

    def record(self, request: dict, input_tokens: int | None) -> None:
        if input_tokens is None:
            self.key = ""  # unknown: the next estimate falls back to the full byte bound
            return
        self.key = self.key_of(request)
        self.items = [_hash(i) for i in request.get("input") or []]
        self.input_tokens = int(input_tokens)


def estimate_request(request: dict, anchor: InputAnchor | None = None) -> Estimate:
    rates = rates_for(request["model"])
    output_upper = int(request["max_output_tokens"])
    items = request.get("input") or []
    method = "byte_bound"
    # "text" carries a JSON output schema for judge requests; it costs input tokens too.
    payload = {k: request.get(k) for k in ("instructions", "input", "tools", "text")}
    n_bytes = len(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    input_upper = math.ceil(n_bytes * _BYTE_INFLATION) + _FRAMING_MARGIN_TOKENS  # always a valid ceiling
    if anchor is not None and anchor.key and anchor.key == InputAnchor.key_of(request) and isinstance(items, list):
        changed = [i for n, i in enumerate(items) if n >= len(anchor.items) or anchor.items[n] != _hash(i)]
        anchored = (anchor.input_tokens + math.ceil(sum(_bytes(i) for i in changed) * _BYTE_INFLATION)
                    + _ITEM_MARGIN_TOKENS * len(changed) + _FRAMING_MARGIN_TOKENS // 4)
        if anchored < input_upper:  # both are ceilings (the anchored one under the stated assumptions)
            input_upper, method = anchored, "anchored"
    usd = (input_upper * rates.get("input_reserve", rates["input"]) + output_upper * rates["output"]) / 1_000_000
    return Estimate(input_upper, output_upper, usd, method)


def cost_from_usage(model: str, usage) -> float:
    """Actual cost from an SDK ``ResponseUsage``. All output tokens, reasoning included, use the output rate."""
    rates = rates_for(model)
    cached = getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", 0) or 0
    uncached = max(usage.input_tokens - cached, 0)
    return (uncached * rates.get("uncached_input_charged", rates["input"]) + cached * rates["cached_input"]
            + usage.output_tokens * rates["output"]) / 1_000_000


@dataclass
class Budget:
    limit_usd: float
    known_usd: float = 0.0
    uncertain_usd: float = 0.0  # upper bounds charged for requests whose real cost is unknown
    requests_sent: int = 0
    log: list[dict] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0 < self.limit_usd <= RUN_CEILING_USD:
            raise BudgetError(f"run budget must be in (0, {RUN_CEILING_USD}] USD, got {self.limit_usd}")

    @property
    def remaining_usd(self) -> float:
        return self.limit_usd - self.known_usd - self.uncertain_usd

    def authorize(self, estimate: Estimate) -> bool:
        return estimate.usd_upper <= self.remaining_usd

    def record_usage(self, model: str, usage, estimate: Estimate) -> float:
        self.requests_sent += 1
        cost = cost_from_usage(model, usage)
        self.known_usd += cost
        self.log.append({"status": "known", "usd": round(cost, 6), "upper_bound_usd": round(estimate.usd_upper, 6)})
        return cost

    def record_uncertain(self, estimate: Estimate, reason: str) -> None:
        self.requests_sent += 1
        self.uncertain_usd += estimate.usd_upper
        self.log.append({"status": "uncertain", "upper_bound_usd": round(estimate.usd_upper, 6), "reason": reason})

    def summary(self) -> dict:
        return {
            "limit_usd": self.limit_usd,
            "known_spend_usd": round(self.known_usd, 6),
            "uncertain_spend_upper_bound_usd": round(self.uncertain_usd, 6),
            "requests_sent": self.requests_sent,
            "cost_is_certain": self.uncertain_usd == 0,
            "pricing_source": PRICING_SOURCE,
            "per_request": self.log,
        }
