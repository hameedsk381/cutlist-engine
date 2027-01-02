# Design rules to approve

<!-- Written by: python -m cutlist_engine.skills.rule_sheet. Change the rules in src/cutlist_engine/skills/, not here. -->

These numbers decide what the planner builds and what the designer check says. They
come from published guides, not from your workshop. A working designer should go
through each one, correct it, and then set `approved=True` on that rule in the code.

## Wardrobe

| Rule | Number | Why | Source | Approved |
|---|---|---|---|---|
| Clear height under a rail for long clothes | **1680 mm** | Gowns, long kurtas and dresses drag on the board below if it is less. | [Houzz India and Asian Paints: 66 to 72 in](https://www.houzz.in/magazine/how-to-design-a-his-and-hers-wardrobe-stsetivw-vs~120301250) | Not yet |
| Clear height under a rail for shirts, folded trousers and sarees on hangers | **1020 mm** | Shorter than this and the hems crease on the board below. | [Houzz India, Asian Paints and Interior Company: 40 in](https://www.houzz.in/magazine/how-to-design-a-his-and-hers-wardrobe-stsetivw-vs~120301250) | Not yet |
| Space between a rail and the board above it | **75 mm** | Hangers need room to lift off the rail. | [Asian Paints: at least 3 in](https://www.beautifulhomes.asianpaints.com/blogs/wardrobe-dimensions-and-measurements) | Not yet |
| Space between shelves for folded clothes | **305 mm** | Less than this and a folded pile will not go in or come out easily. | [Houzz India, Asian Paints and Interior Company: 12 to 15 in](https://www.houzz.in/magazine/how-to-design-a-his-and-hers-wardrobe-stsetivw-vs~120301250) | Not yet |
| Least wardrobe depth where clothes hang | **560 mm** | Hangers are about as wide as shoulders, and the shutters will not close on them. | [Interior Company: at least 22 in for hanging, 24 in is usual](https://www.interiorcompany.com/in/trends/standard-wardrobe-measurements) | Not yet |
| Rail length for one hanging piece | **63 mm** | Packed tighter, clothes crease and are hard to pull out. | [Hunker: about 2 1/2 in each](https://www.hunker.com/13413647/what-is-the-proper-height-for-closet-rods-shelves/) | Not yet |
| Highest rail from the floor | **2030 mm** | Most people cannot reach a hanger above this without a stool. | [Hunker: upper rail at 80 in](https://www.hunker.com/13413647/what-is-the-proper-height-for-closet-rods-shelves/) | Not yet |
| Rail length that needs a support in the middle | **800 mm** | A full rail is heavy and a longer one bends. | [Hettich 25 mm tube: support from 800 mm, never over 1000 mm](https://shop-diy.hettich.com/) **(page not read, confirm this one)** | Not yet |
| Widest hinged shutter | **610 mm** | A wider shutter is heavy on its hinges and needs more floor to open. | [Interior Company: a door is usually 2 ft](https://www.interiorcompany.com/in/trends/standard-wardrobe-measurements) | Not yet |

## Our own choices, with no source

| Choice | Number |
|---|---|
| Narrowest section the planner makes | 400 mm |
| Width given to "some" folded clothes | 450 mm |
| Width given to "lots" of folded clothes | 900 mm |

## What the wardrobe planner does not do

- **Two rails, one above the other.** With the numbers above, two do not fit in a 7 ft
  wardrobe, and in a taller one the upper rail is out of most people's reach.
- **Heavy coats and suits.** Guides ask for 28 to 30 in of depth. The planner does not ask about them.
- **Shoes, lockers, mirrors, pull-outs, sliding shutters and a separate loft.**
- **Children and wheelchair users,** who need lower rails.
