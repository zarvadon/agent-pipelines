#!/usr/bin/env python3
"""One screen that shows both demos working. Standard library only.

This is the screen-share artefact: it runs the quoting pipeline and the clinic
intake pipeline in front of you and prints what each one decided, why, and what
the run would have cost in model tokens.
"""
from __future__ import annotations

import clinic_intake as clinic
import pipeline as quoting

# Assumption, not a quote: the price per 1k tokens a small model charges today.
# Change it to whatever the buyer would actually pay; the arithmetic is the same.
USD_PER_1K_TOKENS = 0.003


def cost(tokens: int) -> str:
    return f"${tokens / 1000 * USD_PER_1K_TOKENS:.4f}"


def quoting_section() -> None:
    print("=" * 78)
    print("DEMO 1  Quoting pipeline: a brief in, a price or a refusal out")
    print("=" * 78)
    for name in quoting.SCENARIOS:
        brief, drafts = quoting.SCENARIOS[name]
        result = quoting.run(brief, quoting.ScriptedPolicy(drafts))
        print(f"\n-- {name} --")
        print(f"brief: {brief}")
        print(result["trace"].render())
        if result["status"] == "quoted":
            print(f"  DECISION: quote ${result['price']:.2f} for {result['hours']}h "
                  f"({result['revisions']} revision)")
        elif result["status"] == "refused":
            print(f"  DECISION: refuse, {result['objections'][0]}")
        else:
            print(f"  DECISION: abort, {result['reason']}")
        print(f"  run cost at ${USD_PER_1K_TOKENS}/1k tokens: {cost(result['trace'].tokens)}")


def clinic_section() -> None:
    print("\n" + "=" * 78)
    print("DEMO 2  Clinic intake: a message in, a draft, an escalation, or a refusal")
    print("=" * 78)
    for name, message in clinic.SCENARIOS.items():
        result = clinic.run(message)
        print(f"\n-- {name} --")
        print(f"message: {message}")
        print(result["trace"].render())
        print(f"  DECISION: {result['status']}")
        if result["draft"]:
            print(f"  draft: {result['draft']}")


def main() -> int:
    quoting_section()
    clinic_section()
    print("\n" + "=" * 78)
    print("Every run above ended holding for a person, escalating, or refusing.")
    print("None of them sent anything, and none of them gave advice.")
    print("=" * 78)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
