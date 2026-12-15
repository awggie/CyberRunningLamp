# CyberRunningLamp — 3D printed housing

![Assembly](renders/assembly_front.png)

The LED module lies flat, LEDs up, on three standoffs above an electronics base. Both of its fin sets stay exposed. A frosted diffuser cap slides over the oval LED boss.

Everything is generated from **`cyberlamp_housing.py`** (CadQuery). Ready-to-print files are in **`output/`**:

| File | What | Print notes |
|---|---|---|
| `01_fit_test_rings` | 4 short oval rings, marked with 1–4 dots | **Print first.** ~15 min. Any material |
| `02_fit_test_template` | Oval ring + 3 hole rings | **Print first.** Drop it over the boss; all 3 small rings should sit centered on the module's holes |
| `02b_hole_gauge` | 3 hole rings on a loose hoop around the boss | ~10 min. O-ring can stay on; the hoop has ~2.5 mm play so the screws, not the boss, locate it. If all 3 screws drop straight through, the lid's standoffs will fit |
| `03_diffuser_cap` | Frosted cap over the LEDs | Natural/white PETG, already flipped upside down. Print on the textured PEI plate for a frosted face. No supports |
| `04_base_tub` | Electronics enclosure | Open side up, no supports. Hex vents are point-up so they print cleanly |
| `05_base_lid` | Lid with module standoffs | Flat, standoffs up, no supports. Use 4+ walls so the screws bite |
| `06_xiao_clamp` | Hold-down bar for the XIAO | Flat, ~5 min. Any color. Screws onto the two bosses beside the cradle, across the shield can |
| `07_button_cap` | Retainer cap for the mode button (3 fits) | As exported, ~10 min, no supports. Notches 1/2/3 = 0 / 0.15 / 0.3 mm clearance per side. Use the tightest one that pushes onto the holder block by hand |
| `00_assembly.step` | Whole lamp with a rough module stand-in | For viewing in Fusion 360 only |

Each part comes as **`.3mf`** (open straight in Bambu Studio), **`.stl`**, and **`.step`** (editable in Fusion 360). The script writes its own 3MF with shared vertices: CadQuery's built-in 3MF export leaves every face's edges unstitched, and Bambu Studio slices that as-is and fills small pilot holes at random (STL import gets stitched by the slicer, 3MF doesn't).

## Fit-test first (about 20 minutes total)

1. **Template:** drop `02` over the boss. Check that each small ring sits centered over a mounting hole; push a screw through each to confirm. If one is off, measure how far and in which direction, and adjust `module_geometry.json`.
2. **Rings:** try the four `01` rings on the boss **with the red O-ring left on**. The O-ring provides the grip, like the original headlamp seal. Each ring has a 0.8 mm lead-in chamfer on its bottom inner edge; push that side on first so it rides up over the O-ring.
   - Rings **1–4** are 2.4 / 2.6 / 2.8 / 3.0 mm clearance per side. Ring 1 is the firmest press; ring 4 barely touches the O-ring.
   - Pick the snuggest ring that still presses on by hand and holds. Set `cap_fit_clearance_per_side` in the script to that ring's value, then regenerate the cap.

**Round 1 results (PLA):** with the O-ring off, 0.3 mm didn't fit and **0.6 mm was snug and good**. With the O-ring on, 1.2 and 1.6 mm were far too tight. Calipers put the O-ring ~2.5–2.6 mm proud per side (47.26 × 54.81 mm on, 42.2 × 49.55 mm off), which set the round 2 range above.

**Round 2 results (PLA, O-ring on):** 2.4 and 2.6 mm didn't fit, 2.8 mm was very snug, and **3.0 mm (ring 4) was snug and good**. The cap is set to **3.0 mm** with the O-ring on. If the cap is printed in a different material (e.g. PETG) and feels off, print ring 4 in that material first. **Confirmed in black PETG: ring 4 fits well**, so 3.0 mm stays.

## Hardware (all from PartsInventory)

| Qty | Part | Inventory | Use |
|---|---|---|---|
| 3 | The module's original Torx self-tapping screws | — | Module → standoffs (3.4 mm pilot holes) |
| 4 | M2.6×10 self-tapping screws | HW-001 | Lid → corner posts (2.5 mm pilots, ~7 mm of bite). Shallow thread, so stop at snug. Use two M2.6×8 in opposite corners for test fits. If a post strips, an M3×6 (HW-001) grabs fresh plastic. HW-005 is 3.9 mm machine screws, too big |
| 1 | 6×6 tactile switch with a tall round actuator (~12 mm) | SW-001 | Mode button: solder the wires to two diagonal legs, press the switch into the pocket behind the front wall (stem through the 3.8 mm hole), then push `07_button_cap` over the holder block with its bar between the leg pairs. **No glue on the switch:** super glue wicked in and seized the first one (2026-12-14). If the cap is loose, a dot of glue on the outside of the sleeve only |
| 1 | XIAO ESP32S3 | MCU-003 | Drops into the cradle, USB-C into the port in the back wall; held down by `06_xiao_clamp` |
| 2 | M2.6×6 self-tapping screws | HW-001 | XIAO clamp → bosses (2.2 mm pilots) |
| 1 | XL6019 boost module | MOD-006 | Front-right pads + side rails. OUT terminal faces the perfboard, IN faces the right wall |
| 1 | 70 × 50 mm perfboard | PROTO-004 | Front-left pads + side rails. Holds the LM317s, transistors and resistors |
| 4 | M2.6×6 self-tapping screws | HW-001 | Boost module → pads (2.2 mm pilots, through its 3.2 mm holes) |
| 4 | M2×5 self-tapping screws | HW-001 | Perfboard → pads (1.6 mm pilots, through its 2.0 mm holes) |

## Inside the base

![Interior layout](renders/base_interior_layout.png)

Red is the XL6019 boost module, green is the driver perfboard (two LM317s standing), and blue is the XIAO in its cradle. Each board sits on four screw pads between two short side rails, so it's located by its edges even if a hole is slightly off. The short ends stay open for the screw terminals and wiring.

- **Boost module:** 49.88 × 28.22 mm, hole centers 43.4 × 21.7 mm (from calipers plus a top-down photo), on 3.5 mm pads.
- **Perfboard:** 70 × 50 mm double-sided proto board (measured 70.02 × 50.03), 1.95 mm corner holes, centers ~1.98 mm in from each edge (hole centers ~66.1 × 46.1 mm). Switched from 60 × 40, which was too cramped for the screw terminals. It sits on 4 mm pads that leave room for solder joints underneath.
- Tallest parts: LM317s reach 27 mm from the desk; the lid underside is at 34 mm.

## Layout facts

- Overall height ≈ **101 mm**. Base is **140 × 92 × 34 mm**.
- The module plate sits 69 mm above the desk. Standoffs are **32 mm** tall to clear the back fins, which measured roughly 27–30 mm deep. Before final assembly, dry-fit the module on the lid; if a back fin touches a standoff or the lid, raise `standoff_height`. **Dry fit 1 (PETG lid, 2026-12-10):** the module dropped onto the standoffs and the fins cleared by about 1 mm, but the module sat turned a couple of degrees clockwise. Its plate and fins run about 2° clockwise of the line through its two bottom holes, and that line had been squared to the lid. The standoffs are now turned `module_twist_deg` = 2.0° counter-clockwise (seen from above) about the base center, along with the wire slot and the vent keep-outs. **Dry fit 2 (2026-12-10): with the 2° turn the module sits square on the lid.**
- **XIAO retention (tub v2, 2026-12-10).** The first tub had a 1 mm lip and a loose 13 × 7 mm port, so the board slid away from the plug and nothing held it down. v2 takes each load mechanically, with no glue on the board:
  - *Plug in:* a full-height front stop at the antenna end (notched at the −X corner for the U.FL plug, which overhangs the edge).
  - *Pull out:* the PCB is wider than the port, so it bears on the back wall.
  - *Wiggle and lift:* the port now hugs the USB-C shell (8.94 × 3.26 mm + 0.4 mm per side; the top edge prints as a short bridge that can sag), so cable loads go into the wall, not the solder joints. The outside recess is 1.6 mm deep so its floor lands at the receptacle face and plugs seat fully. `06_xiao_clamp` presses on the shield can, 3.5–7.0 mm in from the antenna end (clear of the U.FL on one side and the header housings on the other). Its bosses sit 0.2 mm below the can top so the bar bows onto it when screwed down.
  - **Printed v2 (2026-12-11): the XIAO snaps into the cradle and USB-C plugs and unplugs cleanly from outside, even before the clamp is fitted.**
  - *Pin stubs:* 3 mm channels under both long edges so the soldered header (D0–D3) and 5V/GND stubs don't rock the board.
  - Measured with calipers: PCB 1.18 mm, board + can 3.38 mm (can 2.2 mm above the PCB). USB-C overhang (~1.0 mm) is still from a photo. To adjust, change `xiao_pcb_thickness`, `xiao_can_height` or `xiao_usb_overhang`.
- The boost module's OUT terminal ends up ~5 mm from the perfboard edge, so that power run is very short.
- The ESP32's flat antenna has no mount. Stick it to the inside of the back wall left of the XIAO (around x ≈ 0), away from the boost inductor and the module's heatsink.
- LED wires leave through the notch in the cap rim (facing the connector), drop past the plate edge, and go into the base through the slot in the lid.

## Regenerating

```
pip install cadquery
python3 cyberlamp_housing.py           # writes output/
xvfb-run -a python3 render_previews.py # writes renders/ (drop xvfb-run on a desktop)
```

All the key dimensions are named parameters at the top of `cyberlamp_housing.py`.

## Where the numbers come from

`module_geometry.json` combines caliper measurements (oval boss 49.46 × 42.03 mm, boss height 11.9 mm, plate ~3 mm) with a straight-down photo. The photo set the plate outline and the connector location.

**Hole spacing (round 3, calipers):** each pair measured edge to edge on the inside and the outside; the center-to-center distance is the average, so the hole size cancels out. Fin-side ↔ bottom-right **64.05**, fin-side ↔ top **56.09**, bottom-right ↔ top **74.16** mm. The holes are **4.62 mm**, not 4.0 (the earlier spacing assumed 4.0 and was up to 0.7 mm off). **Confirmed with `02b_hole_gauge`: all three screws drop straight through.** The boss position relative to the holes comes from the template fit tests and is good to about ±1 mm; only the template and cap use it, and the cap locates on the boss itself.

The module shown in the renders is a **rough stand-in** for visualization: a convex-hull plate, oval boss, and box-shaped back fins. It isn't a scan.
