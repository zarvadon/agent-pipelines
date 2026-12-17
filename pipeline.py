#!/usr/bin/env python3
"""Four-agent quoting pipeline. Standard library only.

A brief goes in, a priced quote or a refusal comes out. Every step is printed
with the agent that took it, so the whole run is auditable after the fact.

The language-model calls sit behind the Policy interface. The default
ScriptedPolicy is deterministic so the demo and the tests run with no API key
and no network. Swap in a real client by implementing Policy.propose() and
Policy.revise(); nothing else in the pipeline changes.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from typing import Any

RATE_FLOOR = 30.0  # USD/hour, the floor we will not go under
MAX_REVISIONS = 1
TOKEN_BUDGET = 8000  # per run, a hard stop, not a suggestion


# ---------------------------------------------------------------- trace
@dataclass
class Step:
    agent: str
    action: str
    detail: str


@dataclass
class Trace:
    steps: list[Step] = field(default_factory=list)
    tokens: int = 0

    def add(self, agent: str, action: str, detail: str, tokens: int = 0) -> None:
        self.steps.append(Step(agent, action, detail))
        self.tokens += tokens
        if self.tokens > TOKEN_BUDGET:
            raise BudgetExceeded(f"token budget {TOKEN_BUDGET} exceeded at {self.tokens}")

    def render(self) -> str:
        width = max(len(s.agent) for s in self.steps) if self.steps else 0
        return "\n".join(f"  {s.agent.ljust(width)} | {s.action:<10} | {s.detail}" for s in self.steps)


class BudgetExceeded(RuntimeError):
    pass


# ---------------------------------------------------------------- policy
class Policy:
    """The only place a model is consulted."""

    def propose(self, brief: str) -> dict[str, Any]:
        raise NotImplementedError

    def revise(self, draft: dict[str, Any], objections: list[str]) -> dict[str, Any]:
        raise NotImplementedError


class ScriptedPolicy(Policy):
    """Deterministic stand-in for a model. Honest about what it is: no network."""

    def __init__(self, drafts: list[dict[str, Any]]) -> None:
        self._drafts = drafts
        self._calls = 0

    def propose(self, brief: str) -> dict[str, Any]:
        return self._next()

    def revise(self, draft: dict[str, Any], objections: list[str]) -> dict[str, Any]:
        return self._next()

    def _next(self) -> dict[str, Any]:
        if self._calls >= len(self._drafts):
            raise RuntimeError("policy ran out of drafts")
        d = self._drafts[self._calls]
        self._calls += 1
        return json.loads(json.dumps(d))


# ---------------------------------------------------------------- schema
REQUIRED_KEYS = ("deliverables", "hours", "unknowns")


def validate_draft(draft: Any) -> list[str]:
    """Check a model's output before any agent trusts it.

    A real model will eventually return a string, a list, or a dict missing
    keys. Today that used to raise a KeyError three agents later; now it stops
    at the door with a reason a person can read.
    """
    problems: list[str] = []
    if not isinstance(draft, dict):
        return [f"expected an object, got {type(draft).__name__}"]
    for key in REQUIRED_KEYS:
        if key not in draft:
            problems.append(f"missing key '{key}'")
    if "deliverables" in draft and not isinstance(draft["deliverables"], list):
        problems.append("'deliverables' is not a list")
    if "hours" in draft:
        hours = draft["hours"]
        if not isinstance(hours, dict):
            problems.append("'hours' is not an object")
        elif any(not isinstance(v, (int, float)) or v < 0 for v in hours.values()):
            problems.append("'hours' holds a non-number or a negative number")
    if "unknowns" in draft and not isinstance(draft["unknowns"], list):
        problems.append("'unknowns' is not a list")
    deadline = draft.get("deadline")
    if deadline is not None and not isinstance(deadline, str):
        problems.append("'deadline' is not text")
    return problems


# ---------------------------------------------------------------- agents
def intake_agent(brief: str, trace: Trace) -> dict[str, Any]:
    """Normalise the brief. No judgement about the work, only the text."""
    text = " ".join(brief.split())
    trace.add("intake", "clean", f"{len(brief)} chars -> {len(text)} chars", tokens=120)
    return {"text": text}


def scope_agent(brief: dict[str, Any], draft: dict[str, Any], trace: Trace) -> dict[str, Any]:
    """Take the model's scope proposal and mark what it cannot know."""
    deliverables = draft.get("deliverables", [])
    unknowns = list(draft.get("unknowns", []))
    if not deliverables:
        unknowns.append("no deliverables named")
    trace.add("scope", "propose", f"{len(deliverables)} deliverables, {len(unknowns)} unknowns", tokens=300)
    return {"deliverables": deliverables, "unknowns": unknowns, "deadline": draft.get("deadline")}


def estimator_agent(scope: dict[str, Any], draft: dict[str, Any], trace: Trace) -> dict[str, Any]:
    """Hours from the draft, price from the rate card. Refuses to invent either."""
    hours = draft.get("hours", {})
    missing = [d for d in scope["deliverables"] if d not in hours]
    if missing:
        trace.add("estimator", "refuse", f"no hours for: {', '.join(missing)}", tokens=90)
        return {"priced": False, "reason": "hours missing"}
    total_hours = sum(hours[d] for d in scope["deliverables"])
    price = round(total_hours * RATE_FLOOR, 2)
    trace.add("estimator", "price", f"{total_hours}h at ${RATE_FLOOR:.0f}/h = ${price:.2f}", tokens=150)
    return {"priced": True, "hours": total_hours, "price": price}


def critic_agent(scope: dict[str, Any], estimate: dict[str, Any], brief_text: str, trace: Trace) -> dict[str, Any]:
    """Block anything a buyer could disprove. Objections, not opinions."""
    objections: list[str] = []
    if scope["unknowns"]:
        objections.append(f"open unknowns: {'; '.join(scope['unknowns'])}")
    deadline = scope.get("deadline")
    if deadline and deadline.lower() not in brief_text.lower():
        objections.append(f"deadline '{deadline}' does not appear in the brief (invented)")
    if not estimate.get("priced"):
        objections.append(f"not priced: {estimate.get('reason')}")
    elif estimate["price"] < RATE_FLOOR:
        objections.append(f"price ${estimate['price']:.2f} is under the ${RATE_FLOOR:.0f} floor")
    detail = "clean" if not objections else f"{len(objections)} objection(s): {objections[0]}"
    trace.add("critic", "review", detail, tokens=200)
    return {"passed": not objections, "objections": objections}


# ---------------------------------------------------------------- run
def run(brief: str, policy: Policy) -> dict[str, Any]:
    trace = Trace()
    try:
        cleaned = intake_agent(brief, trace)
        draft = policy.propose(cleaned["text"])
        trace.add("orchestrator", "dispatch", "policy.propose -> scope", tokens=40)
        problems = validate_draft(draft)
        if problems:
            trace.add("orchestrator", "abort", f"schema: {problems[0]}")
            return {"status": "aborted", "reason": f"policy output rejected: {problems[0]}",
                    "trace": trace, "revisions": 0}

        revisions = 0
        while True:
            scope = scope_agent(cleaned, draft, trace)
            estimate = estimator_agent(scope, draft, trace)
            verdict = critic_agent(scope, estimate, cleaned["text"], trace)
            if verdict["passed"]:
                return {"status": "quoted", "price": estimate["price"], "hours": estimate["hours"],
                        "trace": trace, "revisions": revisions}
            if revisions >= MAX_REVISIONS:
                return {"status": "refused", "objections": verdict["objections"],
                        "trace": trace, "revisions": revisions}
            revisions += 1
            trace.add("orchestrator", "retry", f"revision {revisions}: {verdict['objections'][0]}", tokens=40)
            try:
                draft = policy.revise(draft, verdict["objections"])
                problems = validate_draft(draft)
                if problems:
                    trace.add("orchestrator", "abort", f"schema: {problems[0]}")
                    return {"status": "aborted", "reason": f"revision rejected: {problems[0]}",
                            "trace": trace, "revisions": revisions}
            except RuntimeError as exc:
                # The model had nothing better to offer. Refuse instead of shipping a
                # quote the critic already rejected; that is the whole point of the critic.
                trace.add("orchestrator", "abort", f"revision unavailable: {exc}")
                return {"status": "refused", "objections": verdict["objections"],
                        "trace": trace, "revisions": revisions}
    except BudgetExceeded as exc:
        # Recording the abort must not re-enter the budget check that just fired.
        trace.steps.append(Step("orchestrator", "abort", str(exc)))
        return {"status": "aborted", "reason": str(exc), "trace": trace, "revisions": 0}


# ---------------------------------------------------------------- scenarios
SCENARIOS: dict[str, tuple[str, list[dict[str, Any]]]] = {
    "clean": (
        "Need a scraper for 3 supplier sites, CSV out, run weekly. Deadline 20 Dec.",
        [{"deliverables": ["scraper"], "hours": {"scraper": 12}, "unknowns": [], "deadline": "20 Dec"}],
    ),
    "ambiguous": (
        "Can you automate our reporting? Not sure what data yet.",
        [{"deliverables": ["report automation"], "hours": {"report automation": 10},
          "unknowns": ["which data sources"], "deadline": None}],
    ),
    "hallucinated": (
        "Small FastAPI service that wraps our model and logs calls.",
        [{"deliverables": ["fastapi service"], "hours": {"fastapi service": 8},
          "unknowns": [], "deadline": "1 January"},
         {"deliverables": ["fastapi service"], "hours": {"fastapi service": 8},
          "unknowns": [], "deadline": None}],
    ),
}


def main(argv: list[str]) -> int:
    names = argv[1:] or list(SCENARIOS)
    for name in names:
        if name not in SCENARIOS:
            print(f"unknown scenario: {name}")
            return 2
        brief, drafts = SCENARIOS[name]
        result = run(brief, ScriptedPolicy(drafts))
        print(f"\n=== {name} ===")
        print(f"brief: {brief}")
        print(result["trace"].render())
        if result["status"] == "quoted":
            print(f"  -> QUOTED ${result['price']:.2f} for {result['hours']}h, {result['revisions']} revision(s)")
        elif result["status"] == "refused":
            print(f"  -> REFUSED after {result['revisions']} revision(s): {result['objections']}")
        else:
            print(f"  -> ABORTED: {result['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
