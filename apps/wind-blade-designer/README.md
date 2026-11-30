# Wind Blade Designer

A Tkinter desktop tool for designing a symmetric tapered wind turbine blade and estimating wind-tunnel performance.

## Setup and launch

Use Python 3.10 or later with Tkinter and a graphical desktop. Run `python -m tkinter` to confirm Tk opens. On Debian or Ubuntu, install `python3-tk` if Tkinter is missing. The app has no third-party Python dependencies. On macOS or Linux, run from the repository root:

```bash
cd apps/wind-blade-designer
python -m venv .venv
.venv/bin/python main.py
```

In PowerShell, run `.\scripts\start-app.ps1 -App wind-blade-designer` from the repository root.


## Design, compare, and export

1. Set blade length, root width and straight length, taper angle per side, tip curve height, and curve resolution. The live preview shows the symmetric outline and fixed 50.8 × 50.8 mm mounting square.
2. Enter wind speed, blade count, air density, tunnel dimensions, system efficiency, load resistance, and generator limits. Enable the hub radius offset when the blade root starts away from the rotor axis.
3. Review calculated performance and use the blade-count comparison to see how the model changes with blade count. Use **Export SVG** to save the outline at millimeter scale. Preserve its dimensions when importing or printing the SVG.

## Estimation model

The app converts the effective rotor radius to meters and computes swept area as π × radius². It computes wind power as ½ × air density × swept area × wind speed³. The Betz limit is 59.3% of wind power. Target tip-speed ratio and power coefficient come from a heuristic table keyed by blade count.

Predicted RPM is target tip-speed ratio × wind speed ÷ radius × 60 ÷ 2π. The app caps that value at the generator RPM limit and scales voltage linearly up to the configured maximum. Estimated electrical power is the lower of the efficiency-adjusted rotor power and voltage² ÷ load resistance. The 30-second energy estimate assumes constant power. The model assumes rotor and generator share the same modeled speed. Use these figures for design comparisons and measure actual output on the physical turbine.

Slider ranges constrain interactive input. The geometry builder clamps the root and tip to the available blade length and warns if taper makes the tip too narrow. It uses an even number of curve segments so the outline reaches the specified tip at the centerline.

## Tests

From this app directory, run `python -m unittest discover -s tests` with a graphical display. On headless Linux, run `xvfb-run -a python -m unittest discover -s tests`.
