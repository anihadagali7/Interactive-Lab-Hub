# Controller case

A 206 × 65 × 27.5 mm case for the Five Star Taxi controller: the Raspberry Pi 5 with its Mini
PiTFT inside, the Qwiic joystick on the left, the red and green Qwiic buttons on the right. The
joystick's housing sits flush with the top, and the button caps stand 1 mm proud.

`controller_case.scad` is the model (OpenSCAD); every size is a named number at the top. The
STL files in `stl/` are exported from it and ready to slice.

## Print

Ready-to-print files for the school's **Bambu Lab X1 Carbon** (0.4 mm nozzle, Bambu PLA Basic,
Textured PEI plate) are in `print/`:

| File | What | Time | PLA |
|---|---|---|---|
| **`print/case3.gcode.3mf`** | **The lid and the tub together on one plate, 15 mm apart: the whole case in one print, with a 5 mm brim to keep the corners down** | 2 h 15 min | 98 g |
| `print/coupon.gcode.3mf` | Two small pieces of the lid, to check the fit first | 15 min | 7 g |
| `print/lid.gcode.3mf` | Top: stick, button and screen openings, posts for the boards and the accelerometer (prints top face down) | 51 min | 30 g |
| `print/tub.gcode.3mf` | Bottom: walls, Pi posts, screw bosses (prints floor down) | 1 h 25 min | 68 g |

For the **Bambu Lab X2D** (same settings, its own presets): `print/coupon-x2d.gcode.3mf` (17 min),
`print/lid-x2d.gcode.3mf` (52 min) and `print/tub-x2d.gcode.3mf` (1 h 26 min). They print with the first nozzle; pick the PLA spool for it
in the filament mapping screen when you start the print. Re-slice with
`python3 slice.py --printer x2d coupon lid tub`.

Open one in Bambu Studio and press Print, send it from Bambu Handy, or copy it to the printer's
SD card. 0.20 mm layers, 3 walls, 20% infill, a 5 mm brim, no supports. If the printer has the smooth Cool
Plate in instead of the textured one, re-slice in Bambu Studio with that plate selected (the bed
temperature differs).

After changing the model: export the STLs (see the top of `controller_case.scad`), then
`python3 slice.py` re-slices the parts and `python3 slice.py case` the combined plate (needs
Bambu Studio installed).

For another printer, slice the STLs in `stl/` with the same settings. The case needs a bed at
least 210 mm long (a Prusa Mini or Bambu A1 mini is too small).

**Print the coupon first.** Screw the joystick and one button onto its posts and check:
the joystick's round housing should be level with the top surface, and the button cap should
stand about 1 mm above it and press without rubbing. If not, change `JOY_HOUSING`, `BTN_BODY`,
`BTN_CAP` or `BTN_CAP_D` in the model and export again.

## Screws

| Where | Screw | How many |
|---|---|---|
| Joystick and buttons onto the lid posts | M3 × 6 (or 4-40 × 1/4"), self-tapping into plastic | 8 |
| Pi onto the tub posts | M2.5 × 6 | 4 |
| Accelerometer onto the lid posts behind the buttons | M2.5 × 6 (its holes are 2.5 mm, too small for M3) | 4 |
| Lid onto the tub, from the top | M3 × 10 countersunk | 4 |

## Not settled yet

- **Button cap diameter** is a guess (10.5 mm). Measure it.
- **Screen height** is a guess: the screen sits about 5 mm below the lid's surface. Measure from
  the table to the screen glass with the PiTFT on the Pi, and the window can be brought closer.
- **Speaker:** not inside yet. A slot in the back wall lets a USB cable out beside the Pi's USB
  ports. Once its size is known it can go inside with a grille in the lid.
- **Cooling:** vents over the Pi's processor and along the front. If the Pi gets an Active Cooler,
  the lid still clears it.
- The Pi's USB-C power cable leaves through a slot in the back wall.
