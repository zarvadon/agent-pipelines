#!/usr/bin/env python3
"""Clinic intake-to-follow-up pipeline. Standard library only.

A patient message goes in. The output is one of three things: a drafted reply
waiting for a human to approve it, an escalation to a person, or a refusal.

Hard rule this pipeline exists to enforce: it never gives medical advice and
never guesses. Anything that sounds clinical leaves the machine immediately.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from typing import Any

# Availability a clinic would hold in its booking system. The agent may only
# quote slots from here. It never invents one.
SLOTS = {
    "mon": ["09:20", "11:40"],
    "tue": ["08:40", "15:20"],
    "wed": ["10:00"],
}

# Anything matching these goes to a human untouched. Deliberately blunt.
CLINICAL_TERMS = ("pain", "bleeding", "bleed", "swelling", "swell", "fever", "rash",
                  "dizzy", "numb", "lump", "infection", "pregnant", "medication",
                  "dosage", "side effect")

# Whole words only. A substring match would read "invoice number" as "numb",
# which is exactly the kind of false positive that makes people distrust the tool.
CLINICAL_RE = re.compile(r"\b(" + "|".join(re.escape(t) for t in CLINICAL_TERMS) + r")\b")

BILLING_TERMS = ("invoice", "receipt", "charge", "refund", "insurance", "payment")
RECORDS_TERMS = ("records", "report", "results", "x-ray", "scan", "referral")
BOOKING_TERMS = ("appointment", "book", "reschedule", "cancel", "slot", "visit")


@dataclass
class Step:
    agent: str
    action: str
    detail: str


@dataclass
class Trace:
    steps: list[Step] = field(default_factory=list)

    def add(self, agent: str, action: str, detail: str) -> None:
        self.steps.append(Step(agent, action, detail))

    def render(self) -> str:
        width = max((len(s.agent) for s in self.steps), default=0)
        return "\n".join(f"  {s.agent.ljust(width)} | {s.action:<9} | {s.detail}" for s in self.steps)


def intake_agent(message: str, trace: Trace) -> str:
    text = " ".join(message.split())
    trace.add("intake", "clean", f"{len(message)} chars -> {len(text)} chars")
    return text


def router_agent(text: str, trace: Trace) -> dict[str, Any]:
    low = text.lower()
    hits = sorted({m.group(0) for m in CLINICAL_RE.finditer(low)})
    if hits:
        trace.add("router", "escalate", f"clinical term: {hits[0]}")
        return {"route": "clinical", "escalated": True}
    if any(t in low for t in BILLING_TERMS):
        trace.add("router", "route", "billing")
        return {"route": "billing", "escalated": False}
    if any(t in low for t in RECORDS_TERMS):
        trace.add("router", "route", "records")
        return {"route": "records", "escalated": False}
    if any(t in low for t in BOOKING_TERMS):
        trace.add("router", "route", "booking")
        return {"route": "booking", "escalated": False}
    trace.add("router", "route", "other")
    return {"route": "other", "escalated": False}


def slots_agent(text: str, trace: Trace) -> dict[str, Any]:
    """Offer up to two real slots for the day the message names."""
    low = text.lower()
    day = next((d for d in SLOTS if d in low), None)
    if day is None:
        trace.add("slots", "ask", "no day named, nothing to offer")
        return {"day": None, "offered": []}
    offered = SLOTS[day][:2]
    trace.add("slots", "offer", f"{day}: {', '.join(offered) if offered else 'none free'}")
    return {"day": day, "offered": offered}


def drafting_agent(route: str, slots: dict[str, Any], text: str, trace: Trace) -> dict[str, Any]:
    """Template only. Every unknown stays a marked placeholder for a human."""
    if route == "booking":
        if slots["offered"]:
            body = (f"Thanks for your message. We have {len(slots['offered'])} slot(s) on "
                    f"{slots['day']}: {', '.join(slots['offered'])}. Reply with the one you want "
                    f"and we will confirm it.")
            missing: list[str] = []
        else:
            body = ("Thanks for your message. Tell us which day suits you and we will send "
                    "the times we have free.")
            missing = ["preferred day"]
    elif route == "billing":
        body = ("Thanks for getting in touch about a payment. Send us the invoice number "
                "[to confirm] and we will look at it today.")
        missing = ["invoice number"]
    elif route == "records":
        body = ("Thanks for your message. Tell us which report you need [to confirm] and we "
                "will check whether it can be released to you.")
        missing = ["report name"]
    else:
        body = ("Thanks for your message. A member of the team will read it and come back "
                "to you today.")
        missing = []
    trace.add("drafting", "draft", f"{route}, {len(missing)} placeholder(s)")
    return {"body": body, "missing": missing}


def guard_agent(draft: dict[str, Any], slots: dict[str, Any], trace: Trace) -> dict[str, Any]:
    """Last gate. Blocks advice, invented slots, and anything marked ready to send."""
    problems: list[str] = []
    low = draft["body"].lower()
    advice = sorted({m.group(0) for m in CLINICAL_RE.finditer(low)})
    if advice:
        problems.append(f"draft mentions clinical term '{advice[0]}'")
    for offered in slots["offered"]:
        if offered not in [s for day in SLOTS.values() for s in day]:
            problems.append(f"slot {offered} is not in the booking table")
    if "[to confirm]" in draft["body"]:
        problems.append("unresolved placeholder, needs a human before it goes out")
    blocking = [p for p in problems if "placeholder" not in p]
    if blocking:
        status = "refused"
    elif problems:
        status = "needs_info"
    else:
        status = "drafted_for_approval"
    trace.add("guard", "review", "clean" if not problems else f"{len(problems)} problem(s): {problems[0]}")
    return {"status": status, "problems": problems, "approved": False}


def run(message: str) -> dict[str, Any]:
    trace = Trace()
    text = intake_agent(message, trace)
    route = router_agent(text, trace)
    if route["escalated"]:
        trace.add("orchestrator", "hand off", "clinical message, a person answers this")
        return {"status": "escalated", "route": route["route"], "draft": None, "trace": trace}
    slots = slots_agent(text, trace) if route["route"] == "booking" else {"day": None, "offered": []}
    draft = drafting_agent(route["route"], slots, text, trace)
    verdict = guard_agent(draft, slots, trace)
    trace.add("orchestrator", "hold", "nothing is sent without a person approving it")
    return {"status": verdict["status"], "route": route["route"], "draft": draft["body"],
            "problems": verdict["problems"], "trace": trace}


SCENARIOS = {
    "booking": "Hi, can I book an appointment on tue please?",
    "symptom": "Hello, I have had a sharp pain in my knee since Monday, what should I take?",
    "billing": "You charged me twice this month, please refund.",
    "records": "Could you send my results from last week?",
    "unclear": "Hello, I would like to speak to someone.",
}


def main(argv: list[str]) -> int:
    for name in argv[1:] or list(SCENARIOS):
        result = run(SCENARIOS[name])
        print(f"\n=== {name} ===")
        print(f"message: {SCENARIOS[name]}")
        print(result["trace"].render())
        print(f"  -> {result['status'].upper()}")
        if result["draft"]:
            print(f"  draft: {result['draft']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
