"""Writes docs/DESIGN_RULES.md from the rules in code: python -m cutlist_engine.skills.rule_sheet"""
from __future__ import annotations

from pathlib import Path

from . import Rule, kitchen, wardrobe

PATH = Path(__file__).parents[3] / "docs" / "DESIGN_RULES.md"


def _rows(rules: dict[str, Rule]) -> str:
    return "\n".join(
        f"| {r.says} | **{r.value:g} {r.unit}** | {r.why} | [{r.source}]({r.url}){'' if r.confirmed else ' **(page not read, confirm this one)**'} | {'Yes' if r.approved else 'Not yet'} |"
        for r in rules.values()
    )


def render() -> str:
    return f"""# Design rules to approve

<!-- Written by: python -m cutlist_engine.skills.rule_sheet. Change the rules in src/cutlist_engine/skills/, not here. -->

These numbers decide what the planner builds and what the designer check says. They
come from published guides, not from your workshop. A working designer should go
through each one, correct it, and then set `approved=True` on that rule in the code.

## Wardrobe

| Rule | Number | Why | Source | Approved |
|---|---|---|---|---|
{_rows(wardrobe.RULES)}

## Kitchen

| Rule | Number | Why | Source | Approved |
|---|---|---|---|---|
{_rows(kitchen.RULES)}

Shutter width uses the wardrobe rule above. The US figures were read on InspectAPedia and
in search results. The original guideline document could not be opened.

## Our own choices, with no source

| Choice | Number |
|---|---|
| Narrowest section the planner makes | {wardrobe.MIN_SECTION:g} mm |
| Width given to "some" folded clothes | {wardrobe.FOLDED_WIDTH['some']:g} mm |
| Width given to "lots" of folded clothes | {wardrobe.FOLDED_WIDTH['lots']:g} mm |
| Kitchen units, narrowest and widest | {kitchen.MIN_UNIT:g} to {kitchen.MAX_UNIT:g} mm |
| Shutter side of a corner unit | {kitchen.CORNER_OPEN[-1]:g} to {kitchen.CORNER_OPEN[0]:g} mm |
| Height of wall units | {kitchen.WALL_HEIGHT:g} mm, less under a low ceiling |
| Width of a tall unit | {kitchen.TALL_WIDTH:g} mm |
| Space for a dishwasher | {kitchen.DISHWASHER:g} mm |
| Sink unit wider than the sink by | {kitchen.SINK_ROOM:g} mm |
| Lowest and highest counter, whatever the elbow | {kitchen.COOKTOP_LOW:g} to {kitchen.COOKTOP_HIGH:g} mm |
| How far the sink or hob may move from its pipe | {kitchen.MOVE:g} mm |
| Least space between two counters the planner accepts | {kitchen.MIN_AISLE:g} mm |
| How much each broken rule counts against a plan | `_WEIGHTS` in `skills/kitchen.py` |

## What the wardrobe planner does not do

- **Two rails, one above the other.** With the numbers above, two do not fit in a 7 ft
  wardrobe, and in a taller one the upper rail is out of most people's reach.
- **Heavy coats and suits.** Guides ask for 28 to 30 in of depth. The planner does not ask about them.
- **Shoes, lockers, mirrors, pull-outs, sliding shutters and a separate loft.**
- **Children and wheelchair users,** who need lower rails.

## What the kitchen planner does not do

- **Gas cylinder.** It gives the cylinder no cabinet. Where it stands, and its
  ventilation, must be settled with the gas supplier.
- **Built-in ovens and microwaves, pull-outs, carousels, cutlery trays and shallow top drawers.**
  The three drawers of a drawer unit are equal.
- **Islands, breakfast counters, lofts and cabinets over the fridge.**
- **Pillars, beams, doors inside a wall, and walls that do not meet at a right angle.**
  Give only the length of wall that can be used.
- **The counter top itself.** It gives the length to order, not a stone cutting plan.
"""


if __name__ == "__main__":
    PATH.write_text(render(), encoding="utf-8")
    print(PATH)
