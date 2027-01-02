"""Designer skills: what a good interior designer knows, in a form code can hold to.

A skill has three parts:

* rules:   each a number with a reason and a source (`Rule`), for a designer to approve
* planner: turns a client's brief into a unit, using the rules
* review:  checks any unit against the rules, whoever designed it

A language model may turn a client's words into a brief, and nothing more. It
never supplies a rule, a size or a verdict.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    value: float
    unit: str
    says: str
    why: str
    source: str          # who says so, with their own figure
    url: str
    confirmed: bool = True    # False: the page could not be read, only a search summary of it
    approved: bool = False    # set True once a working designer has agreed to it


@dataclass(frozen=True)
class Finding:
    """One thing a designer would point out. `text` is a template so the app can translate it."""
    rule: str
    level: str           # "fix" or "consider"
    text: str
    values: dict[str, float]
