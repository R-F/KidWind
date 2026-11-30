import math
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from main import BladeDesignerApp


class BladeDesignerTest(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.app = BladeDesignerApp(self.root)
        self.root.update()
        self.addCleanup(self.cancel_pending_callbacks)

    def cancel_pending_callbacks(self):
        for callback_id in self.root.tk.call("after", "info"):
            self.root.after_cancel(callback_id)

    def set_inputs(self, **values):
        for key, value in values.items():
            self.app.vars[key].set(value)

    def test_default_geometry_preview_and_svg(self):
        def wait_for_polygon():
            if any(self.app.canvas.type(item) == "polygon" for item in self.app.canvas.find_all()):
                self.root.quit()
            else:
                self.root.after(10, wait_for_polygon)

        self.root.after(10, wait_for_polygon)
        deadline = self.root.after(2000, self.root.quit)
        self.root.mainloop()
        self.root.after_cancel(deadline)
        self.assertIn("polygon", [self.app.canvas.type(item) for item in self.app.canvas.find_all()])
        self.set_inputs(blade_length_mm=300, tip_curve_height_mm=40, curve_segments=21)
        points, _ = self.app._build_blade_polygon_mm()
        self.assertIn((0.0, 300.0), points)
        self.assertIn((-25.4, -50.8), points)
        self.assertIn((25.4, -50.8), points)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blade.svg"
            with patch("main.filedialog.asksaveasfilename", return_value=str(path)), patch("main.messagebox.showinfo"):
                self.app.export_svg()
            svg = ElementTree.parse(path).getroot()
            self.assertEqual(svg.attrib["height"], "360.800mm")
            self.assertIsNotNone(svg.find("{http://www.w3.org/2000/svg}polygon"))

    def test_independent_performance_calculation(self):
        self.set_inputs(blade_length_mm=200, blade_count=3, air_density=1.2,
                        wind_speed_mps=4, generator_max_rpm=900, generator_max_v=9,
                        load_resistance_ohm=30, system_efficiency_pct=50,
                        use_hub_radius_offset=True, hub_radius_mm=50)
        result = self.app.estimate_wind_performance()
        self.assertAlmostEqual(result["radius_m"], 0.25)
        self.assertAlmostEqual(result["rotor_area_m2"], math.pi / 16)
        self.assertAlmostEqual(result["rpm_pred"], 88 * 30 / math.pi)
        self.assertAlmostEqual(result["rpm_used"], 840.3380995252074)
        self.assertAlmostEqual(result["gen_voltage_est_v"], 8.403380995252074)
        self.assertAlmostEqual(result["joules_30s_est"], 47.50088092227767)
        self.set_inputs(generator_max_rpm=500)
        self.assertEqual(self.app.estimate_wind_performance()["rpm_used"], 500)

    def test_zero_negative_and_extreme_values(self):
        for wind_speed in (0, -2):
            self.set_inputs(wind_speed_mps=wind_speed)
            result = self.app.estimate_wind_performance()
            self.assertEqual(result["rpm_used"], 0)
            self.assertEqual(result["joules_30s_est"], 0)
        self.set_inputs(blade_length_mm=20, root_straight_mm=100,
                        tip_curve_height_mm=90, curve_segments=0)
        _, meta = self.app._build_blade_polygon_mm()
        self.assertEqual(meta["used_params"]["root_straight_mm"], 20)
        self.assertEqual(meta["used_params"]["tip_curve_height_mm"], 0)
        self.assertTrue(meta["warnings"])
