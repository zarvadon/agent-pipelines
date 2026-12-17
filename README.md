# Four-agent quoting pipeline

A brief goes in. A priced quote or a refusal comes out. Every step is printed
with the agent that took it, so the run is auditable afterwards.

No API key, no network, no dependencies. Python 3.10+ standard library only.

    python3 pipeline.py            # runs three scenarios
    python3 -m unittest -v         # seven tests

## What is actually being demonstrated

The interesting part of a multi-agent pipeline is not that several models talk
to each other. It is that a bad answer gets stopped before it reaches a client.
So the critic is a first-class agent, and the pipeline refuses rather than
guessing:

- a brief with an open unknown is **refused**, not priced ("which data sources")
- an invented deadline is **caught**, sent back once, and the quote only goes
  out after the deadline is gone
- hours the estimator does not have are **never estimated**; it refuses
- a run that exceeds its token budget **aborts** instead of finishing expensively

Three scenarios ship in the box: `clean` prices at $360 for 12 hours,
`ambiguous` refuses, `hallucinated` is caught and corrected in one revision.

## Where the model sits

Every language-model call is behind `Policy.propose()` and `Policy.revise()`.
The default `ScriptedPolicy` is deterministic, which is why the demo and the
tests run offline. To run it against a real model, implement those two methods
and change nothing else. The trace, the critic and the budget guard are the
same code either way.

## Failure modes this does not hide

- **Cost**: a real model per step is the expensive part. The token budget is a
  hard stop, not an estimate, and it is set per run.
- **Schema drift**: the agents assume a dict with `deliverables`, `hours`,
  `unknowns`, `deadline`. A model will eventually return something else. It is
  now checked at the door: a bad shape aborts the run with a named reason
  instead of failing three agents later. It still cannot repair the shape on
  its own, and it does not retry a malformed answer.
- **One revision only**: the loop refuses after a single retry. That is a
  deliberate ceiling, not a claim that one retry is always enough.
- **The critic is rule-based**: it catches invented deadlines and missing
  hours. It does not judge whether the estimate is *good*, only whether it is
  defensible.

---

# Second demo: clinic intake to follow-up

A patient message goes in. Out comes one of three things: a drafted reply
waiting for a person to approve it, an escalation to a human, or a refusal.

    python3 clinic_intake.py       # five scenarios
    python3 -m unittest -v         # fifteen tests across both demos

The rule the pipeline enforces: **it never gives medical advice and never
guesses.** Anything that sounds clinical leaves the machine immediately, before
a draft exists.

- a booking request gets the real free slots from the clinic's table, never an
  invented one
- "what should I take for the pain" is **escalated**, with no draft at all
- a billing question gets a reply that asks for the invoice number, and the
  reply is marked **needs a human** until someone fills it in
- the final guard refuses any draft containing clinical wording, any slot that
  is not in the booking table, and anything still holding a placeholder
- nothing is ever sent or approved by the machine. Every run ends holding for
  a person or handing off to one.

Failure modes this does not hide:

- **Keyword routing is blunt.** "I am in pain about my bill" escalates to a
  human. That is the safe direction to be wrong in, and it is still wrong.
- **Substring matching bit us once.** The first version read "invoice number"
  as the clinical term "numb" and refused a billing reply. The regression test
  `test_the_word_number_is_not_a_clinical_term` exists because of it.
- **No scheduling integration.** Slots come from a dict. A real clinic needs
  the booking system, which is where the actual work is.
- **It cannot judge severity.** It routes by words, not by risk. A person
  still decides what is urgent.

---

# The screen-share

    python3 showcase.py

Runs both pipelines end to end and prints, for every scenario, which agent did
what, what the pipeline decided, and what the run cost in model tokens. That
cost line is arithmetic at an assumed price per 1k tokens (`USD_PER_1K_TOKENS`
in `showcase.py`), not a quote for anybody's model; change the constant and the
number changes.

Twenty-two tests cover the three files:

    python3 -m unittest discover -v

CI runs the same command on every push (`.github/workflows/tests.yml`).
