"""Writes docs/DESIGN_RULES.md from the rules in code: python -m cutlist_engine.skills.rule_sheet"""
from __future__ import annotations

from pathlib import Path

from . import wardrobe

PATH = Path(__file__).parents[3] / "docs" / "DESIGN_RULES.md"


def render() -> str:
    rows = "\n".join(
        f"| {r.says} | **{r.value:g} {r.unit}** | {r.why} | [{r.source}]({r.url}){'' if r.confirmed else ' **(page not read, confirm this one)**'} | {'Yes' if r.approved else 'Not yet'} |"
        for r in wardrobe.RULES.values()
    )
    return f"""# Design rules to approve

<!-- Written by: python -m cutlist_engine.skills.rule_sheet. Change the rules in src/cutlist_engine/skills/, not here. -->

These numbers decide what the planner builds and what the designer check says. They
come from published guides, not from your workshop. A working designer should go
through each one, correct it, and then set `approved=True` on that rule in the code.

## Wardrobe

| Rule | Number | Why | Source | Approved |
|---|---|---|---|---|
{rows}

## Our own choices, with no source

| Choice | Number |
|---|---|
| Narrowest section the planner makes | {wardrobe.MIN_SECTION:g} mm |
| Width given to "some" folded clothes | {wardrobe.FOLDED_WIDTH['some']:g} mm |
| Width given to "lots" of folded clothes | {wardrobe.FOLDED_WIDTH['lots']:g} mm |

## What the wardrobe planner does not do

- **Two rails, one above the other.** With the numbers above, two do not fit in a 7 ft
  wardrobe, and in a taller one the upper rail is out of most people's reach.
- **Heavy coats and suits.** Guides ask for 28 to 30 in of depth. The planner does not ask about them.
- **Shoes, lockers, mirrors, pull-outs, sliding shutters and a separate loft.**
- **Children and wheelchair users,** who need lower rails.
"""


if __name__ == "__main__":
    PATH.write_text(render(), encoding="utf-8")
    print(PATH)
