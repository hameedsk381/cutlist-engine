# Cutlist Engine User Guide

This guide covers the end-to-end workflow for turning CAD exports or furniture descriptions into reviewed cutlists, sheet layouts, DXF files, G-code, and shop-floor labels.

## 1. What the Engine Does

Cutlist Engine extracts manufacturable plywood panels from 3D model exports, groups matching parts, nests them onto sheet stock, and emits manufacturing artifacts.

Outputs can include:

- `report.json`: full extraction, model quality, material, and waste report.
- `cutlist.csv`: grouped part list for spreadsheets and purchasing.
- `sheet_layout.html`: visual sheet layout for review and printing.
- `labels.html`: printable part labels.
- `dxf/sheet_*.dxf`: layered CAD/CAM sheet files.
- `gcode/sheet_*.nc`: RS-274 G-code when enabled.

## 2. Supported Inputs

Use millimeter-scale geometry.

- `.obj`: common SketchUp, Blender, Rhino, Fusion export.
- `.stl`: ASCII or binary mesh.
- `.dae`: Collada with node names and transforms.
- `.glb` / `.gltf`: glTF 2.0 (export as a single `.glb`; a `.gltf` with a separate `.bin` is not accepted).
- `.dxf`: 3DFACE, MESH, and POLYFACE MESH entities.
- `.json`: mesh triangle format for integrations and tests.

The engine reads geometry, not design intent. The cleaner the model, the cleaner the output.

**Using SketchUp?** Read [docs/SKETCHUP_GUIDE.md](docs/SKETCHUP_GUIDE.md): how to model
boards so they can be cut, the SketchUp extension's check screen and every message it
shows, exporting by file, and troubleshooting.

## 3. Model Preparation Checklist

Before export:

- Model every panel as a closed solid with real thickness.
- Hide screws, hinges, handles, dowels, reference lines, hardware, and decorative geometry.
- Keep panels planar when they are meant to be sheet goods.
- Name groups/components clearly, such as `left_side`, `drawer_front_top`, or `back_panel`.
- Export in millimeters or scale the model to millimeters before processing.
- Use consistent material thickness across panels unless you plan to use materials/overrides.

Avoid:

- Single flat faces without thickness.
- Decorative meshes mixed with panels.
- Overlapping duplicate panels.
- Curved organic meshes unless they are real panels to cut.
- Tiny hardware that can be mistaken for micro-parts.

### No 3D model? Design the unit in Boardline

On **New cutting plan**, choose **Design it here**.

1. Pick what you are making: a whole kitchen (see below), wardrobe, kitchen base, wall unit, tall unit, loft or bookshelf.
2. Set the width, height, depth and skirting in mm, then the shutters, drawers, shelves and sections.
   **Auto** sections adds an upright wherever a shelf would be longer than 900 mm.
3. Turn the unit by dragging it. **Look inside** hides the shutters, and tapping a board shows its name and size.
4. Press **Make cutting plan**. The plan uses exactly the sizes shown.

Boardline stops you when a board would not fit on your sheet, and names the board. A back too big for one
sheet is joined behind an upright. To change a unit later, open its plan and press **Change the design**.
Check your quote afterwards: labour, hardware and front areas stay as you typed them.

**Different sections.** Press **Arrange each section** to give every section its own width, drawers and
shelves. Leave a width empty to share what is left. **Set shelf heights** places each shelf, measured from
the top of the bottom board to the underside of the shelf. **Arrange them for me** goes back to even sections.

**Plan it from the clothes (wardrobes).** Set the outside size, then say how many long clothes, shirts and
sarees on hangers have to fit, how much is folded and how many drawers you want. Boardline sets the sections,
rails, shelves and drawers, and says how many pieces do not fit. Everything can be changed afterwards. If AI
is switched on you can paste what your client said instead; it only fills in the numbers, and lists what to
ask when something is missing. Check the numbers before you plan.

**Plan a whole kitchen.** Choose **Whole kitchen**, pick the walls that get cabinets (one wall, an L, two facing
walls or a U) and give the length you can use on each. Say where the water point, gas point and window are if
you know, and the widths of the fridge, hob, chimney and sink. Press **Plan this kitchen**.

- You get every cabinet in one 3D view, a plan from above, and the length of counter top to order.
- The sink goes under the window when it can. The chimney and window stay free of wall units, and corners get
  the filler strips that let drawers and handles clear.
- Tap a cabinet (B1, W1, T1) to choose shutters, drawers or open, and the number of shelves. To move or resize
  cabinets, change the room and plan again. That replaces the changes you made to single cabinets.
- The whole kitchen is one cutting plan, one order list and one quote. Each board is named after its cabinet,
  like "B3: Left side". A quote per sq ft counts the fronts that show, without the hidden part of a corner.
- In a small kitchen something has to give. The designer check says what: for example too little counter beside
  the hob.
- It does not place a gas cylinder, built-in oven, island or loft, and it does not plan the stone.

**Designer check.** While you change a kitchen, it points out a hob with no room beside it or in front of a
window, too little counter by the sink, long walks and narrow passages. While you change a wardrobe, Boardline points out rails that are too low, too high or too
long, shelves that are too close or may sag, and shutters that are too wide. It is advice: you can still make the
cutting plan. The rules and where each one comes from are in `docs/DESIGN_RULES.md`. They come from published
guides and have not been approved by a practising designer yet.

**Cutouts.** Press **Add a cutout**, or tap a board and press **Cut a hole**. Choose a rectangle or a round
hole and give its distance from two edges of the board, to the nearest side of the hole. A distance of 0
makes a notch. Take the cut-out size of a sink or hob from its manual. Boardline refuses a cutout that leaves
less than 10 mm of board at an edge or between two holes.

Cutouts are in the DXF and G-code files. For a workshop that cuts by hand, the plan and the workshop link
list each one with its distances, measured on the finished board as it stands in the unit, seen from the front.
If a board has a different laminate on each face, check which face is up before a machine cuts it.

Shelves are fixed, not adjustable, and shutters are always equal widths across the whole front.

## 4. Quick Upload Workflow

Use the main page for quick extraction and layout review.

1. Start the server:

   ```powershell
   $env:PYTHONPATH = "src"
   python -m uvicorn cutlist_engine.server:app --port 8000
   ```

2. Open `http://localhost:8000/`.
3. Drop a supported model file into the upload box.
4. Set:
   - Sheet width and height.
   - Material thickness.
   - Saw kerf.
5. Click `Generate Cutlist`.
6. Review:
   - Sheet count.
   - Waste percentage.
   - Reusable offcuts.
   - Cutlist table.
   - Sheet layout preview.

The quick page is best for estimates and fast visual checks. Use the operator review workflow before cutting real stock.

### PDF quote for your client

Open **Quote for your customer**, fill in labour, hardware, margin and the customer's name, and press **Save quote**. Then press **Download PDF quote**. The PDF has your studio name, logo, contact details, GST number and terms at the top, the customer's name, the price, what it covers, and your notes.

- **Your costs and margin never appear.** With **Show a price breakdown** on, the price is split into material, hardware and labour lines, with your margin spread across them so the lines add up to the total.
- Set your studio details once under **Your studio details for quotes**: logo (PNG or JPEG, under 1 MB), name, phone, email, address, GST number and rate, how long the quote is valid, an accent colour and your terms. GST is added on top of the price and shown as its own line.
- Tick **Include the parts list** to add the cut list at the end.
- Amounts are in whole rupees with Indian grouping (12,34,567).
- **Write names and notes in English letters.** The PDF cannot print Hindi yet; if the customer name or a note has Hindi letters the download stops and says which field.
- If the 3D model has problems, a warning sits above the button. Fix them before you send a price.

### Client jobs: one quote for the whole interior

The app opens on **Client jobs**. Set your studio name, logo and GST at the bottom of that page first. A job holds one client's whole interior, room by room.

- **Carpentry** comes from your cutting plans. In a room, press **New carpentry from a design** to make one; it joins that room by itself. Or pick a finished project and its price is taken from the quote saved on it, so you never type it twice. Change that quote and the job follows.
- **Other work** such as false ceiling, painting, electrical points or countertops is a quantity and your rate, in sq ft, running ft, numbers or as a lump sum. Add what it costs you to see what you keep.
- **Your design fee** can be a percent of the work, a rate per sq ft of floor or a fixed amount. A discount comes off before tax.
- **No half-finished totals.** If a unit has no quote yet, the job shows no total, the PDF is refused and the client's link says the price is not ready.
- **Your costs and what you keep** are shown only to you. The client sees each room, its work and the total with GST. Untick **Show the client quantities and rates** to show amounts only.
- Studio details, GST and terms come from **Your studio details for quotes**. The PDF needs English letters; the client's link prints any language.
- If a whole home and one of its units are both in the job, a warning says it is counted twice.
- Planning the units together saves board but does not change the client's price: that comes from each unit's own quote.

### Client approval

When a job's quote is ready, press **Send version 1 for approval**. That fixes the price, tax, terms and note exactly as they are, and your client's link shows that version from then on.

- **Your client** opens the link, types their name and presses **Approve**, or asks for a change and says what. You see who answered, when, and what they wrote. You also get an email if the server is set up to send mail.
- **Edit the job freely.** Nothing you change reaches the client until you send another version. A new version replaces one that is still waiting.
- **Changes become priced extras.** After an approval, the next version shows the client what is new, changed or removed since the version they approved, and what it does to the total. The approved version stays agreed until they approve the new one.
- **A version runs out** after the number of days in your studio details. The client can no longer approve it then, so send it again.
- **Take it back** if you sent a mistake. An approved version cannot be taken back.
- Each version has its own PDF. The PDF of an approved one says who approved it and when.
- **What this proves:** the client's name is what they typed, and anyone with the link could type it. It is a clear dated record, not a verified signature. For a large order, get a signed PDF as well.
- Turning the link off stops the client from opening or approving anything. Your record of versions stays.

### Payments

**Set the stages with the quote.** Under **Fee, payment stages and note**, say when your client pays, such as 50% advance, 40% when carpentry reaches the site and 10% at handover. They must make 100%. Your client sees the rupee amounts and approves them with the quote. Without stages, the whole amount is one payment.

**Record money as it moves.** Under **Payments** on the job, press **Money received** or **Money spent**. Boardline only keeps the record. It does not move money, connect to your bank or check that a payment arrived.

- **Tick a stage when the work reaches it.** Its money is then due. The jobs list shows what each client owes and the total due from everyone.
- **Your client's link** shows each stage, what is due, what they have paid and what is left. It never shows what you spent.
- **Approved extras are a line of their own.** An advance that was paid in full stays paid when a later version adds work. If a later version costs less, the reduction comes off the last stages.
- **What you keep** compares the agreed price before tax with your planned cost, or with what you really spent once that is higher.
- Money received pays off the stages you have ticked first, then the later ones.
- An entry can be removed if it was typed by mistake, not edited. Deleting a job deletes its payment records.
- This is not an accounts book. Give your accountant the real bills and bank statement, and ask them about GST and TDS.

### Purchases

Open **Purchases** on a client job to see everything its carpentry needs: boards, laminate, edge tape and hardware from all its cutting plans, added up.

1. Tick what you want from one vendor and press **Order … ticked**. Type the vendor, the rates you agreed, and tax or transport. You can add anything else by hand. Save it as a draft.
2. Press **Copy the order** and send it to the vendor yourself. The message has the items, the delivery address and the date. It leaves out your client's name. Boardline does not send it.
3. Press **I have ordered this**. The items and rates are then fixed.
4. When a delivery comes, type how much of each came, or press **Everything came**.
5. Press **Record a payment** as you pay. It is also added to the job's money spent.

- **Plan units together first.** If a whole home is made of exactly the same units as the job, its list is used, because sharing sheets needs fewer. If one of its units has changed since, a note asks you to plan the home again.
- **Nothing is bought twice.** The list shows what is already in orders, drafts included, and what is left.
- **Hardware marked "suggested"** was worked out from part names. Check it before you order.
- **Orders count as costs** as soon as they are placed. What you still owe vendors is in **What you keep**, so the profit does not look better than it is.
- **Cancel the rest** drops what has not come. What came stays counted and still has to be paid for.
- If you rename a board or change a design after ordering, a warning lists what you ordered that the plan no longer asks for.
- Material for other work, such as paint or tiles, is not in the list. Add it by hand.

### On site: tasks, snags and photos

Open **On site** on a client job to keep track of the work.

- **Tasks and snags** have a room, a person and a date. Late ones turn red. Tick one when it is done.
- **Copy the list for your team** makes a message of everything still to do, grouped by person, to paste into a chat.
- **Photos** can be added several at a time. Set the room first and it applies to all of them.
- **Everything is private until you press the eye** beside it. Then your client sees it through **See the work on site** on their link: tasks being done and done, and photos by date. They never see who does the work. Press the eye again to take it back.
- **Location is removed.** Phone photos carry the place they were taken. Boardline saves a new, smaller copy without it and does not keep the original, so keep your own if you need full size.
- Photos can be JPEG, PNG or WebP, up to 20 MB each. If an iPhone photo is refused, set Camera, Formats to Most Compatible.
- Each account has a limit on photo space, shown under **Add photos**. Deleting a photo, a job or your account deletes its files.
- Ask before you photograph people, and before you show a client's home to anyone else.

### Your team

A small firm can share one account's work. Open **Your team** at the bottom of the **Client jobs** page, type a person's email, choose what they join as, and press **Invite**. They get a link by email, or you can copy it and send it yourself. It works once, for 7 days, and only for that email.

| | Partner | Staff |
|---|---|---|
| Client jobs, rooms and quantities | Yes | See only |
| Cutting plans, labels, workshop link | Yes | Yes |
| Material needed, deliveries | Yes | Yes |
| Ask for material (a draft without rates) | Yes | Yes |
| Site tasks, snags and photos | Yes | Add and change, not delete |
| Choose what the client sees | Yes | No |
| Prices, costs, quotes, payments, profit | Yes | **Never** |
| Studio details, client links | Yes | No |
| Invite and remove people | Only the owner | No |

- **Staff see no amounts anywhere,** in downloads either. Do not write prices in a job name, a room name, an order note or the workshop note, because staff can read those.
- A cutting plan made by staff uses your latest sheet price for that size, so your costs stay right.
- **Removing someone** ends their access at once. Their work stays with you.
- An existing Boardline account can join only if it has no work of its own, because that work would be hidden. Invite another email instead.
- You can have up to 10 people besides you. Everyone shares your monthly cutting plans and photo space.

### Whole home

Plan a kitchen, wardrobes and other units as one job. Finish each unit as its own project first, then press **Whole home** on the projects page, tick the units, say how many of each and what to call them, and press **Plan units together**.

- **Shared sheets.** Every unit's parts are packed again together, so the leftover of one sheet can hold another unit's parts. The home's page says how many sheets this saves.
- **Give the workshop the home's plan only.** The saving is real only if they cut from it. The units' own plans use different sheets.
- Every part and label starts with its unit's name, such as "Kitchen: Left side", so parts can be sorted after cutting.
- The order list, vendor check, labels, cutting order, exports and quote all work on the home. The PDF lists the units.
- **Copied when you make the home:** each unit's tape, grain, laminate, board names, prices and hardware. Different named laminates stay separate; unnamed ones are counted together, so name them first. The quote is copied only if every unit has one.
- The thickness used by most parts becomes the home's main board. Other thicknesses get their own sheets.
- **If you change a unit later**, the home says it is out of date. Press **Plan the home again**. Labour, hardware and front areas on the home are not changed, so check them.
- Deleting a unit's project leaves the home's finished plan as it is, but you must remove that unit before the home can be planned again.
- A home can have up to 30 different units, 20 of each, and 2,000 parts.

### Link for your client

At the bottom of **Quote for your customer**, press **Make the link** (or **Share** on the projects page). Your client sees your logo and studio details, their name, what the job covers, the price with GST, your note and your terms. The price lines are the same as in the PDF quote.

- **They never see** your costs, margin, sheet counts, waste or parts list. Send the workshop link to whoever is cutting.
- **Until you save a quote, there is no price on the page.** The card warns you.
- The page always shows your latest quote, so a change of price appears on a link you have already sent. Send the PDF as well if you need a fixed record.
- **Turn the link off** stops it working. A new link gets a new address.

### Link for the workshop

Open **Link for the workshop** on a finished plan and press **Make the link**. Send it to your carpenter or factory. It opens on a phone without signing in, in English or Hindi, and prints cleanly.

- **They see:** each sheet drawn with numbered parts, sizes, tape, laminate and grain, the cutting order, the material needed, your note, and downloads for labels, the parts list and machine files.
- **They never see** prices, costs, your quote or your client's name. Do not type a price into the note or the project name.
- **It is not the client's link.** Your client has their own link, described above. Each can be turned off without affecting the other.
- **The address stays the same** and always shows your current plan. While a plan is being made again, the page says "STOP: do not cut yet" and the files are held back.
- **Versions.** Every sheet carries a version number. It goes up when the cutting, tape, laminate, hardware or note changes, and not for a price change. If a printout shows another number than the page, it is old.
- For a whole home, send the home's link, not the units' links. The page warns the workshop if a unit was changed after the home was planned.

### Price of each board

A plan often uses more than one board, such as 18 mm for the carcass and 6 mm for the back. Enter what one sheet of each costs at the top of **Quote for your customer** and press **Save quote**. The material cost, your margin and the quote change at once; the cutting plan itself does not, so there is no need to re-run it.

Until you enter a price for a thinner board, the main sheet price is used for it and an amber note says so, because your cost is then probably too high. Prices you enter are filled in for your next projects with the same sheet size. Check them when market rates move.

### Price by front area (rate per sq ft)

In **Quote for your customer**, choose **Rate per sq ft of front** to price the job the way built-in furniture is usually sold: height × width of the unit as you face it, times your rate.

- The size of the front is filled in from the 3D model, taking the smallest side as the depth. **Check it.** It is wrong for a unit that is deeper than it is wide or tall, and one box around an L-shaped kitchen is not its front area, so add a row for each wall. Plans made before this feature have no size until you re-run them.
- Add rows for units with their own rate, such as a loft.
- Fill in labour, hardware and other costs as well. The table then shows what the rate leaves you after costs, in rupees and as a percentage of your costs, and turns red if the rate loses money.
- The PDF and the shared link show the customer each front area, its rate and the total. Your costs and margin stay hidden. **Show a price breakdown** has no effect on this kind of quote.
- With **Costs plus margin**, a line under the total shows what your price works out to per sq ft, so you can compare it with the going rate.

### Material order list

Open **Material order list** on a finished plan to see what to buy: board sheets by thickness, laminate, edge tape and hardware. It has no prices, so you can send it to a dealer as it is. Press **Copy as a message** to paste it into a chat, or **Download for Excel (CSV)**.

- **Boards** are the new sheets the cutting plan uses. The waste is already in that number, so no percentage is added. Pieces from your saved offcuts are not counted. Add whole **Spare** sheets if you want some in hand, and type the brand or grade so the dealer knows what to send.
- **Laminate** starts at none, because many boards are bought already laminated. Open **Choose laminate for each part** to set it. There are two kinds, a main laminate and an inner one, so shutters and carcass can differ. Each panel is counted 5 mm bigger on every edge for trimming, and fitted onto 2440 × 1220 mm sheets. If your workshop presses laminate onto full sheets before cutting, order one laminate sheet per board sheet for each side instead.
- **Edge tape** is the plan's length plus 10%, split by board thickness because that decides the tape width.
- **Hardware** starts with hinges and drawer channels worked out from part names such as "Shutter" and "Drawer side". It is only a suggestion: check it, and add handles, screws and the rest yourself. Once you save your own list, it is kept when the plan is re-run.
- A warning appears if some parts are too big for a sheet or the 3D model has problems. Fix those before ordering.

### Check a vendor's quote

Open **Check a vendor's quote** on a finished plan and type the quantities a carpenter or vendor gave you, in sheets or square feet. Add their rates if you have them. Press **Compare with the plan** and each line you filled in gets a verdict:

- **In line with the plan** or **a fair allowance**: up to one extra sheet or 10%, whichever is more. For edge tape the allowance is 20%. Hardware is counted, so any extra is a question.
- **Ask what it is for**: more than that. If you typed a rate, you see what the extra is worth.
- **Possible only with a tighter layout**: fewer whole sheets than the plan. **Not enough**: less than the parts' own area.

If there is anything to ask, a polite message to the vendor is ready to copy. It does not mention money. Treat a gap as a question, not proof: the vendor may cut by hand, quote work that is not in your model, or press laminate onto full sheets. The check does not say whether a rate is high or low.

Square feet use the trade size, so a 2440 × 1220 mm sheet counts as 32 sq ft. The comparison uses the plan's own sheets and leaves out any spares you added. Set laminate and hardware in the order list first; suggested hardware counts are not used to question a vendor.

### Problems with the 3D model

When the model behind a plan has real problems, a warning card sits at the top of the plan page, before the numbers. The software measures each problem itself: parts bigger than the sheet, many solids that are not flat panels (handles, legs, decoration), too many different thicknesses, sheets that are mostly empty, many sizes rebuilt from loose faces, and a failed confidence check. Each comes with the numbers found and how to fix it.

When AI is on, it also explains the problems in plain words and lists what to do in the 3D program. It is given only the measured facts, and any answer that contains a number not in those facts is thrown away, so you then see the software's own wording alone. With AI off you always see the software's wording. Parts with no names are mentioned under "Good to know" and do not trigger the card.

### Cutting order (panel saw)

Under the sheet drawing, **Cutting order** lists the straight edge-to-edge saw cuts that turn each sheet into its parts, in the order to make them:

- Cuts are grouped into stages. Stage 1 is across the whole sheet; later stages cut the strips and pieces those make.
- Each step names the piece in your hands (for example `2135 × 516`) and how far from its top or left edge to cut. Distances are to the near side of the blade; the blade (the kerf) cuts into the gap beyond.
- "Trim the waste" steps remove leftover edge material. One trim serves every part in the piece.
- A step ends with the parts it finishes (`part #4 done`), using the numbers in the parts list.
- Tick **Show the cut lines on the sheet** to draw the cuts, numbered, over the drawing. Click a step to highlight its line. The printed plan lists the steps under each sheet.

Projects planned before this feature have no cutting order. Press the re-run button on the project to get one. A sheet that cannot be cut with straight cuts says so instead of showing steps; the nesting does not produce such sheets today.

## 5. Operator Review Workflow

Use `/review` for production jobs.

1. Open `http://localhost:8000/review`.
2. Upload a model.
3. Enter:
   - Material thickness.
   - Kerf.
   - Sheet width and height.
   - Sheet cost.
   - Minimum sliver size.
4. Click `Extract boards`.
5. Review each detected board:
   - Check dimensions.
   - Check confidence.
   - Inspect polygon thumbnails.
   - Rename parts when useful.
   - Reject false positives.
6. Proceed to machine setup.
7. Configure G-code settings if needed.
8. Generate artifacts.
9. Download only the artifacts needed for the job.

Keyboard shortcuts in review:

- `A`: accept all.
- `R`: reject all.
- `/`: focus search.
- `Enter`: proceed.

## 6. Understanding Model Confidence

The model-quality gate protects against misleading cutlists.

The engine lowers confidence when:

- Opposite faces do not pair cleanly.
- Surfaces are unmatched.
- Thickness is inconsistent.
- Micro-parts are discarded.
- Too few surfaces become boards.

If the job is gated, fix the model first. Use force only when a skilled operator has manually verified that the extracted geometry is correct.

## 7. Sheet and Kerf Settings

Sheet size should match real stock, for example:

- 2440 x 1220 mm.
- 3050 x 1525 mm.
- Custom vendor sheet sizes.

Kerf is the cutter or blade width. The engine offsets cut paths by half the kerf so the finished part size is correct.

Typical starting values:

- Panel saw: 3.0 mm.
- Scoring saw: 3.2 mm.
- CNC router: 1.5 to 6.0 mm depending on bit.

Always calibrate kerf on the actual machine.

## 8. DXF Output

DXF files are written per sheet and include layers:

- `SHEET`: sheet boundary.
- `PART`: outer cut path.
- `PART_FINISH`: finished outline when kerf is used.
- `HOLE`: interior cutout path.
- `HOLE_FINISH`: finished cutout outline when kerf is used.
- `OFFCUT_REUSE`: reusable offcut areas.
- `OFFCUT_SCRAP`: scrap offcuts.
- `LABEL`: part labels and annotations.
- `GRAIN`: grain direction arrows.

Load DXF files into your CAD/CAM package and verify scale, origin, layers, and tool compensation before cutting.

## 9. G-code Output

G-code is generated from the reviewed session when enabled.

Default output:

- Metric units.
- Absolute coordinates.
- XY plane.
- Safe Z retract.
- Spindle start when RPM is greater than zero.
- Multi-pass cutting.
- Interior holes before outer perimeters.

Important settings:

- Feed rate: lateral cutting speed.
- Plunge rate: Z feed speed.
- Spindle RPM: set to `0` for workflows that should suppress spindle commands.
- Cut depth: total negative Z depth.
- Pass depth: maximum depth per pass.
- Safe Z: travel height above stock.

Before shop use:

- Air-cut the program.
- Confirm work offset.
- Confirm units.
- Confirm Z-zero convention.
- Confirm clamp clearance.
- Confirm tool diameter and kerf assumptions.

## 10. Grain, Priority, Materials, and Overrides

The CLI supports sidecar JSON files for production control.

Overrides can set:

- `grain_locked`
- `priority`
- `edge_band`
- `material`
- `label`

Materials can set:

- Thickness.
- Sheet size.
- Sheet cost.
- Currency.
- Default grain lock.

Review files can accept, reject, or rename detected boards outside the UI.

Example:

```json
{
  "panel_001": {
    "grain_locked": true,
    "priority": "visible",
    "edge_band": [2, 0, 2, 0],
    "material": "veneer_oak_18",
    "label": "Left Side"
  }
}
```

## 11. CLI Workflow

Install locally:

```powershell
python -m pip install -e .
```

Run a basic job:

```powershell
cutlist-engine input.obj --output-dir out
```

Run with production settings:

```powershell
cutlist-engine input.obj --output-dir out `
  --sheet-width 2440 `
  --sheet-height 1220 `
  --thickness 18 `
  --kerf 3.2 `
  --sheet-cost 55 `
  --overrides overrides.json `
  --materials materials.json `
  --review review.json `
  --gcode
```

## 12. API Deployment Controls

For production API use, configure:

- `CUTLIST_API_TOKEN`: enables bearer-token auth for `/api/*`.
- `CUTLIST_MAX_UPLOAD_MB`: upload size limit.
- `CUTLIST_MAX_TRIANGLES`: geometry complexity limit.
- `CUTLIST_SESSION_DIR`: persisted session/artifact directory.
- `CUTLIST_SESSION_TTL_HOURS`: stale session cleanup window.

Run behind HTTPS in production. Preserve `CUTLIST_SESSION_DIR` if users need sessions and downloads to survive process restarts.

Health endpoint:

```text
GET /healthz
```

## 13. Troubleshooting

No boards extracted:

- The model may contain flat faces without thickness.
- The expected thickness may be wrong.
- Decorative geometry may dominate the model.

Too many false boards:

- Hide hardware and tiny details.
- Increase minimum sliver size.
- Reject bad detections in `/review`.

Wrong dimensions:

- Check model units.
- Confirm export scale.
- Verify material thickness.

DXF or G-code looks wrong in CAM:

- Check units.
- Check origin.
- Check layer visibility.
- Confirm whether the CAM software applies its own tool compensation.

High waste:

- Try alternate sheet sizes.
- Review grain locks.
- Check whether hidden parts can rotate.
- Review reusable offcuts.

## 14. Production Safety Checklist

Before cutting:

- Model confidence passed or was manually approved.
- Every extracted board was reviewed.
- False positives were rejected.
- Material thickness matches stock.
- Kerf matches the machine/tool.
- Sheet dimensions match stock.
- G-code was simulated or air-cut.
- Machine zero and clamps were verified.
- Operator accepted final artifacts.

The engine can automate extraction and layout, but the final manufacturing release should remain an operator-approved step.
