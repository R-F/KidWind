"""
Symmetrical Taper Wind Blade Designer + Live Performance Estimator (mm, SVG export)

Refactor notes in this version
------------------------------
- Fixed right-side "Estimated Performance" text clipping by making the right panel wider,
  using a scrollable panel, and giving result labels more wrap width.
- Made estimates feel "live":
  * Geometry sliders update preview + estimates immediately
  * Performance sliders update estimates immediately
  * Any variable change triggers a scheduled redraw (debounced)
- Fixed ttk background lookup crash in ScrollableFrame on some Windows themes.

Important engineering note
--------------------------
Performance numbers are theoretical first-pass estimates (physics + heuristics).
They are useful for comparison and tuning direction, not final competition prediction.
"""

import math
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


MM_PER_INCH = 25.4
MOUNT_SQUARE_MM = 2.0 * MM_PER_INCH  # 50.8 mm


class ScrollableFrame(ttk.Frame):
    """Simple vertical scrollable frame for dense controls/results."""
    def __init__(self, parent, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)

        # ttk widgets may not expose "background" via cget across themes/platforms.
        # Use a safe fallback color for the canvas.
        canvas_bg = "white"

        self.canvas = tk.Canvas(self, highlightthickness=0, bg=canvas_bg)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.configure(yscrollcommand=self.vsb.set)

        self.canvas_window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")

        # Mousewheel support scoped to hover (prevents scrolling random widgets)
        self._hovering = False
        self.canvas.bind("<Enter>", lambda e: setattr(self, "_hovering", True))
        self.canvas.bind("<Leave>", lambda e: setattr(self, "_hovering", False))

        # Windows / macOS
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
        # Linux
        self.canvas.bind_all("<Button-4>", self._on_mousewheel_linux, add="+")
        self.canvas.bind_all("<Button-5>", self._on_mousewheel_linux, add="+")

    def _on_inner_configure(self, _event=None):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self.canvas.itemconfigure(self.canvas_window, width=event.width)

    def _on_mousewheel(self, event):
        if not self._hovering:
            return
        if event.delta:
            self.canvas.yview_scroll(int(-event.delta / 120), "units")

    def _on_mousewheel_linux(self, event):
        if not self._hovering:
            return
        if event.num == 4:
            self.canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self.canvas.yview_scroll(1, "units")


class BladeDesignerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Symmetrical Taper Wind Blade Designer + Estimator (mm → SVG)")
        self.root.geometry("1580x900")
        self.root.minsize(1280, 780)

        # Debounce redraw so slider drags feel live without thrashing
        self._redraw_after_id = None

        # Track slider widgets if needed later
        self._slider_bindings = []

        self._build_ui()
        self._attach_live_traces()
        self._schedule_redraw()

    # -----------------------------
    # UI
    # -----------------------------
    def _build_ui(self):
        self.main = ttk.Frame(self.root, padding=10)
        self.main.pack(fill="both", expand=True)

        # Three columns: geometry controls, preview, performance panel
        self.left = ttk.Frame(self.main, width=390)
        self.left.pack(side="left", fill="y")
        self.left.pack_propagate(False)

        self.center = ttk.Frame(self.main)
        self.center.pack(side="left", fill="both", expand=True, padx=(10, 10))

        # Wider right panel + scrollable content to avoid clipping
        self.right = ttk.Frame(self.main, width=470)
        self.right.pack(side="left", fill="both")
        self.right.pack_propagate(False)

        # Variables
        self.vars = {
            # Blade geometry
            "blade_length_mm": tk.DoubleVar(value=457.2),   # 18"
            "root_width_mm": tk.DoubleVar(value=70.0),
            "root_straight_mm": tk.DoubleVar(value=60.0),
            "taper_angle_deg": tk.DoubleVar(value=3.5),     # per side from vertical
            "tip_curve_height_mm": tk.DoubleVar(value=25.0),
            "curve_segments": tk.IntVar(value=24),

            # Preview options
            "show_dims": tk.BooleanVar(value=True),
            "show_centerline": tk.BooleanVar(value=True),

            # Performance inputs
            "wind_speed_mps": tk.DoubleVar(value=4.0),
            "blade_count": tk.IntVar(value=3),
            "air_density": tk.DoubleVar(value=1.225),
            "system_efficiency_pct": tk.DoubleVar(value=55.0),  # overall rotor->electrical
            "load_resistance_ohm": tk.DoubleVar(value=30.0),

            # Tunnel / generator assumptions
            "tunnel_width_in": tk.DoubleVar(value=48.0),
            "tunnel_height_in": tk.DoubleVar(value=48.0),
            "generator_max_rpm": tk.DoubleVar(value=4500.0),
            "generator_max_v": tk.DoubleVar(value=10.0),

            # Optional advanced
            "use_hub_radius_offset": tk.BooleanVar(value=False),
            "hub_radius_mm": tk.DoubleVar(value=0.0),
        }

        # ---------------- Left panel: geometry controls ----------------
        ttk.Label(self.left, text="Blade Geometry", font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(
            self.left,
            text=(
                "All dimensions are in mm.\n"
                "Preview auto-fits your screen (zoomed view), export is true scale.\n"
                f"Mounting square is fixed at {MOUNT_SQUARE_MM:.1f} x {MOUNT_SQUARE_MM:.1f} mm (2x2\")."
            ),
            justify="left"
        ).pack(anchor="w", pady=(0, 10))

        # Geometry sliders
        self._add_slider(self.left, "Blade vertical length (mm)", self.vars["blade_length_mm"], 100, 1000, 1)
        self._add_slider(self.left, "Root width (mm)", self.vars["root_width_mm"], 20, 200, 0.5)
        self._add_slider(self.left, "Root straight length (mm)", self.vars["root_straight_mm"], 0, 250, 0.5)
        self._add_slider(self.left, "Taper angle per side (deg)", self.vars["taper_angle_deg"], 0.0, 20.0, 0.1)
        self._add_slider(self.left, "Tip curve height (mm)", self.vars["tip_curve_height_mm"], 0, 150, 0.5)
        self._add_slider(self.left, "Curve smoothness (segments)", self.vars["curve_segments"], 4, 80, 1)

        # Preview options
        prev_frame = ttk.LabelFrame(self.left, text="Preview Options", padding=8)
        prev_frame.pack(fill="x", pady=(10, 6))
        ttk.Checkbutton(
            prev_frame, text="Show dimensions", variable=self.vars["show_dims"],
            command=self._schedule_redraw
        ).pack(anchor="w")
        ttk.Checkbutton(
            prev_frame, text="Show centerline", variable=self.vars["show_centerline"],
            command=self._schedule_redraw
        ).pack(anchor="w")

        # Geometry info
        self.geom_info = ttk.LabelFrame(self.left, text="Computed Geometry", padding=8)
        self.geom_info.pack(fill="x", pady=(8, 8))
        self.geom_info_labels = {}
        for key in ["tip_width", "taper_run", "warnings"]:
            lbl = ttk.Label(self.geom_info, text="", wraplength=350, justify="left")
            lbl.pack(anchor="w", pady=1, fill="x")
            self.geom_info_labels[key] = lbl

        # Buttons
        btn_row = ttk.Frame(self.left)
        btn_row.pack(fill="x", pady=(6, 6))
        ttk.Button(btn_row, text="Export SVG", command=self.export_svg).pack(side="left", fill="x", expand=True)
        ttk.Button(btn_row, text="Reset Defaults", command=self.reset_defaults).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

        # Status line
        self.status_var = tk.StringVar(value="Ready.")
        ttk.Label(self.left, textvariable=self.status_var, relief="sunken", padding=(6, 4)).pack(fill="x", pady=(8, 0))

        # ---------------- Center panel: preview canvas ----------------
        ttk.Label(self.center, text="Blade Preview", font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=(0, 4))
        self.canvas = tk.Canvas(self.center, bg="white", highlightthickness=1, highlightbackground="#cccccc")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self._schedule_redraw())

        # ---------------- Right panel: performance controls/results (scrollable) ----------------
        self.right_scroll = ScrollableFrame(self.right)
        self.right_scroll.pack(fill="both", expand=True)

        right_inner = self.right_scroll.inner

        ttk.Label(right_inner, text="Performance Estimator", font=("Segoe UI", 15, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(
            right_inner,
            text="Theoretical first-pass model for KidWind-style tunnel testing.",
            justify="left",
            wraplength=430
        ).pack(anchor="w", pady=(0, 8), fill="x")

        perf_inputs = ttk.LabelFrame(right_inner, text="Inputs", padding=8)
        perf_inputs.pack(fill="x", pady=(0, 8))

        self._add_slider(perf_inputs, "Wind speed (m/s)", self.vars["wind_speed_mps"], 0.1, 20.0, 0.1)
        self._add_slider(perf_inputs, "Blade count", self.vars["blade_count"], 1, 12, 1)
        self._add_slider(perf_inputs, "Air density (kg/m³)", self.vars["air_density"], 0.9, 1.4, 0.001)
        self._add_slider(perf_inputs, "System efficiency (%)", self.vars["system_efficiency_pct"], 1, 100, 0.5)
        self._add_slider(perf_inputs, "Load resistance (Ω)", self.vars["load_resistance_ohm"], 0.1, 200.0, 0.1)

        tunnel_gen = ttk.LabelFrame(right_inner, text="Tunnel + Generator Assumptions", padding=8)
        tunnel_gen.pack(fill="x", pady=(0, 8))
        self._add_slider(tunnel_gen, "Tunnel width (in)", self.vars["tunnel_width_in"], 12, 120, 0.1)
        self._add_slider(tunnel_gen, "Tunnel height (in)", self.vars["tunnel_height_in"], 12, 120, 0.1)
        self._add_slider(tunnel_gen, "Generator max RPM", self.vars["generator_max_rpm"], 500, 10000, 1)
        self._add_slider(tunnel_gen, "Generator max voltage (V)", self.vars["generator_max_v"], 1, 50, 0.1)

        adv = ttk.LabelFrame(right_inner, text="Advanced (Optional)", padding=8)
        adv.pack(fill="x", pady=(0, 8))
        ttk.Checkbutton(
            adv,
            text="Use hub radius offset in swept radius",
            variable=self.vars["use_hub_radius_offset"],
            command=self._schedule_redraw,
        ).pack(anchor="w")
        self._add_slider(adv, "Hub radius offset (mm)", self.vars["hub_radius_mm"], 0, 200, 0.5)

        # Performance results panel
        self.perf_results_frame = ttk.LabelFrame(right_inner, text="Estimated Performance", padding=10)
        self.perf_results_frame.pack(fill="x", expand=False, pady=(0, 8))

        self.perf_result_labels = {}
        result_keys = [
            "radius", "rotor_area", "tunnel_area", "blockage",
            "wind_power", "betz", "tsr_target", "tsr_actual",
            "cp", "rpm_pred", "rpm_used", "voltage",
            "rotor_power", "elec_power", "joules_30s", "perf_warnings"
        ]
        for key in result_keys:
            lbl = ttk.Label(
                self.perf_results_frame,
                text="",
                justify="left",
                wraplength=425,
                anchor="w"
            )
            lbl.pack(anchor="w", pady=1, fill="x")
            self.perf_result_labels[key] = lbl

        compare_row = ttk.Frame(right_inner)
        compare_row.pack(fill="x", pady=(0, 6))
        ttk.Button(compare_row, text="Compare 1–12 Blades", command=self.show_blade_count_comparison).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(compare_row, text="Copy Summary", command=self.copy_performance_summary).pack(
            side="left", fill="x", expand=True, padx=(6, 0)
        )

    def _attach_live_traces(self):
        """
        Make updates feel live for all relevant parameters.
        Any variable write schedules a redraw; debounce prevents excessive redraws.
        """
        for _, var in self.vars.items():
            var.trace_add("write", self._on_any_var_changed)

    def _on_any_var_changed(self, *_):
        self._schedule_redraw()

    def _schedule_redraw(self, delay_ms=20):
        """Debounced redraw so sliders feel immediate but not jittery."""
        if self._redraw_after_id is not None:
            try:
                self.root.after_cancel(self._redraw_after_id)
            except Exception:
                pass
        self._redraw_after_id = self.root.after(delay_ms, self._draw_preview)

    def _add_slider(self, parent, label, var, from_, to, resolution=1):
        """
        Patched slider helper (safe for ttk.Scale callbacks).
        Avoids calling scale.set() from inside callback to prevent re-entrant Tcl errors.
        Also updates values immediately while dragging.
        """
        frame = ttk.Frame(parent)
        frame.pack(fill="x", pady=3)

        top = ttk.Frame(frame)
        top.pack(fill="x")

        ttk.Label(top, text=label).pack(side="left")
        value_label = ttk.Label(top, width=12, anchor="e")
        value_label.pack(side="right")

        scale = ttk.Scale(frame, from_=from_, to=to, orient="horizontal")
        scale.pack(fill="x", pady=(2, 0))
        scale.set(float(var.get()))

        updating = {"busy": False}

        def fmt_value():
            if isinstance(var, tk.IntVar):
                return f"{var.get()}"
            if label.startswith("Air density"):
                return f"{float(var.get()):.3f}"
            return f"{float(var.get()):.1f}"

        def update_label(*_):
            value_label.config(text=fmt_value())

        def on_scale(value):
            if updating["busy"]:
                return
            updating["busy"] = True
            try:
                raw = float(value)
                if isinstance(var, tk.IntVar):
                    snapped = int(round(raw))
                    if var.get() != snapped:
                        var.set(snapped)
                else:
                    snapped = round(raw / resolution) * resolution
                    snapped = float(f"{snapped:.6f}")
                    if abs(float(var.get()) - snapped) > 1e-9:
                        var.set(snapped)

                update_label()
                self._schedule_redraw(delay_ms=10)
            finally:
                updating["busy"] = False

        var.trace_add("write", update_label)
        update_label()
        scale.configure(command=on_scale)

        self._slider_bindings.append((label, var, scale, value_label, resolution))

    # -----------------------------
    # Geometry generation
    # -----------------------------
    def _get_params(self):
        return {
            "blade_length_mm": float(self.vars["blade_length_mm"].get()),
            "root_width_mm": float(self.vars["root_width_mm"].get()),
            "root_straight_mm": float(self.vars["root_straight_mm"].get()),
            "taper_angle_deg": float(self.vars["taper_angle_deg"].get()),
            "tip_curve_height_mm": float(self.vars["tip_curve_height_mm"].get()),
            "curve_segments": int(self.vars["curve_segments"].get()),
        }

    def _build_blade_polygon_mm(self):
        """
        Returns:
            pts: list[(x_mm, y_mm)] polygon points in mm (not repeated endpoint)
            meta: dict with computed values and warnings

        Coordinate system:
            y = 0 at top of mounting square / root start
            y increases upward along blade
            mounting square extends to y = -50.8
            centerline at x = 0
        """
        p = self._get_params()

        L = max(1.0, p["blade_length_mm"])
        root_w = max(1.0, p["root_width_mm"])
        root_len = max(0.0, p["root_straight_mm"])
        angle_deg = max(0.0, p["taper_angle_deg"])
        tip_curve_h = max(0.0, p["tip_curve_height_mm"])
        segs = max(4, p["curve_segments"])
        segs += segs % 2  # Include the centerline apex in the sampled outline.

        warnings = []

        if root_len > L:
            root_len = L
            warnings.append("Root straight length clamped to blade length.")

        if tip_curve_h > L:
            tip_curve_h = L
            warnings.append("Tip curve height clamped to blade length.")

        y_tip_shoulder = max(root_len, L - tip_curve_h)

        if L - tip_curve_h < root_len:
            y_tip_shoulder = root_len
            tip_curve_h = max(0.0, L - y_tip_shoulder)
            warnings.append("Tip curve adjusted to avoid overlapping root section.")

        taper_run = max(0.0, y_tip_shoulder - root_len)
        half_root = root_w / 2.0

        inward = math.tan(math.radians(angle_deg)) * taper_run
        half_tip = half_root - inward

        min_half_tip = 0.5  # 1 mm minimum tip width
        if half_tip < min_half_tip:
            half_tip = min_half_tip
            warnings.append("Taper angle too large for current dimensions; tip width clamped to 1.0 mm.")

        tip_width = 2.0 * half_tip

        sq = MOUNT_SQUARE_MM
        half_sq = sq / 2.0

        pts = []
        # Mount square
        pts.append((-half_sq, -sq))
        pts.append((half_sq, -sq))
        pts.append((half_sq, 0.0))

        # Transition to blade root width
        pts.append((half_root, 0.0))

        # Root straight right edge
        if root_len > 0:
            pts.append((half_root, root_len))

        # Taper to tip shoulder
        if y_tip_shoulder > root_len:
            pts.append((half_tip, y_tip_shoulder))
        else:
            if root_len == 0:
                pts.append((half_tip, 0.0))

        # The quadratic control point sets the peak at the requested blade length.
        p0 = (half_tip, y_tip_shoulder)
        p1 = (0.0, 2.0 * L - y_tip_shoulder)
        p2 = (-half_tip, y_tip_shoulder)

        for i in range(1, segs + 1):
            t = i / segs
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + (t ** 2) * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + (t ** 2) * p2[1]
            pts.append((x, y))

        # Left side down
        if y_tip_shoulder > root_len:
            pts.append((-half_root, root_len))
        elif root_len == 0:
            pts.append((-half_root, 0.0))

        if root_len > 0:
            pts.append((-half_root, 0.0))

        pts.append((-half_sq, 0.0))

        meta = {
            "tip_width_mm": tip_width,
            "taper_run_mm": taper_run,
            "warnings": warnings,
            "used_params": {
                "blade_length_mm": L,
                "root_width_mm": root_w,
                "root_straight_mm": root_len,
                "taper_angle_deg": angle_deg,
                "tip_curve_height_mm": tip_curve_h,
                "curve_segments": segs,
            }
        }
        return pts, meta

    # -----------------------------
    # Performance estimation
    # -----------------------------
    def _effective_radius_m(self):
        blade_len_m = max(0.0, float(self.vars["blade_length_mm"].get()) / 1000.0)
        if self.vars["use_hub_radius_offset"].get():
            hub_m = max(0.0, float(self.vars["hub_radius_mm"].get()) / 1000.0)
            return blade_len_m + hub_m
        return blade_len_m

    def estimate_wind_performance(self, blade_count=None):
        if blade_count is None:
            blade_count = int(self.vars["blade_count"].get())

        R = max(1e-6, self._effective_radius_m())
        A_rotor = math.pi * R * R

        tunnel_w_m = max(1e-9, float(self.vars["tunnel_width_in"].get()) * 0.0254)
        tunnel_h_m = max(1e-9, float(self.vars["tunnel_height_in"].get()) * 0.0254)
        A_tunnel = tunnel_w_m * tunnel_h_m
        blockage = A_rotor / A_tunnel if A_tunnel > 0 else float("inf")

        rho = max(0.1, float(self.vars["air_density"].get()))
        V = max(0.0, float(self.vars["wind_speed_mps"].get()))
        P_wind = 0.5 * rho * A_rotor * (V ** 3)
        P_betz = 0.593 * P_wind

        # Heuristic map for TSR and Cp by blade count (starter model)
        heuristic = {
            1: (7.5, 0.30),
            2: (6.5, 0.36),
            3: (5.5, 0.42),
            4: (4.8, 0.40),
            5: (4.2, 0.37),
            6: (3.8, 0.34),
            7: (3.5, 0.31),
            8: (3.2, 0.29),
            9: (2.9, 0.26),
            10: (2.6, 0.23),
            11: (2.3, 0.20),
            12: (2.1, 0.18),
        }
        n_blades = max(1, min(12, int(blade_count)))
        tsr_target, cp_peak = heuristic.get(n_blades, (5.5, 0.35))

        if V > 0 and R > 0:
            omega_target = tsr_target * V / R  # rad/s
            rpm_pred = omega_target * 60.0 / (2.0 * math.pi)
        else:
            rpm_pred = 0.0

        generator_max_rpm = max(1.0, float(self.vars["generator_max_rpm"].get()))
        generator_max_v = max(0.0, float(self.vars["generator_max_v"].get()))
        rpm_used = min(rpm_pred, generator_max_rpm)

        if V > 0 and R > 0:
            omega_used = rpm_used * 2.0 * math.pi / 60.0
            tsr_actual = (omega_used * R) / V
        else:
            tsr_actual = 0.0

        cp_used = min(cp_peak, 0.593)
        P_rotor_est = cp_used * P_wind

        eta = max(0.0, min(1.0, float(self.vars["system_efficiency_pct"].get()) / 100.0))
        P_elec_est_by_eff = P_rotor_est * eta

        V_gen_est = generator_max_v * (rpm_used / generator_max_rpm) if generator_max_rpm > 0 else 0.0
        V_gen_est = max(0.0, min(generator_max_v, V_gen_est))

        R_load = max(1e-9, float(self.vars["load_resistance_ohm"].get()))
        P_load_from_voltage = (V_gen_est ** 2) / R_load if R_load > 0 else 0.0

        # Conservative blend: do not claim electrical output > aero*eff estimate
        P_elec_est = min(P_elec_est_by_eff, P_load_from_voltage)
        joules_30s = P_elec_est * 30.0

        warnings = []
        if blockage > 0.10:
            warnings.append(f"Blockage ratio is {blockage * 100:.1f}% (tunnel effects may be significant).")
        if blockage > 0.30:
            warnings.append("High blockage: open-air assumptions are likely poor.")
        if rpm_pred > generator_max_rpm:
            warnings.append("Predicted RPM exceeds generator max; RPM was capped.")
        if n_blades >= 8:
            warnings.append("High blade count increases solidity; drag/stall losses may dominate.")
        if n_blades <= 2:
            warnings.append("Low blade count may struggle with startup torque under load.")
        if V <= 0:
            warnings.append("Wind speed is zero or near zero; estimates collapse to zero.")
        if eta > 0.85:
            warnings.append("System efficiency assumption is optimistic for a student turbine setup.")

        return {
            "blade_count": n_blades,
            "radius_m": R,
            "rotor_area_m2": A_rotor,
            "tunnel_area_m2": A_tunnel,
            "blockage_ratio": blockage,
            "wind_power_w": P_wind,
            "betz_limit_w": P_betz,
            "tsr_target": tsr_target,
            "tsr_actual": tsr_actual,
            "cp_heuristic": cp_peak,
            "cp_used": cp_used,
            "rpm_pred": rpm_pred,
            "rpm_used": rpm_used,
            "gen_voltage_est_v": V_gen_est,
            "rotor_power_est_w": P_rotor_est,
            "elec_power_est_w": P_elec_est,
            "joules_30s_est": joules_30s,
            "warnings": warnings,
        }

    def _update_performance_panel(self):
        try:
            est = self.estimate_wind_performance()
        except Exception as e:
            self.perf_result_labels["perf_warnings"].config(text=f"Performance error: {e}", foreground="#b91c1c")
            return

        self.perf_result_labels["radius"].config(text=f"Effective rotor radius: {est['radius_m']:.4f} m")
        self.perf_result_labels["rotor_area"].config(text=f"Swept area (πR²): {est['rotor_area_m2']:.4f} m²")
        self.perf_result_labels["tunnel_area"].config(text=f"Tunnel area: {est['tunnel_area_m2']:.4f} m²")
        self.perf_result_labels["blockage"].config(text=f"Blockage ratio: {est['blockage_ratio'] * 100:.2f}%")

        self.perf_result_labels["wind_power"].config(text=f"Wind power in swept area: {est['wind_power_w']:.3f} W")
        self.perf_result_labels["betz"].config(text=f"Betz limit (59.3%): {est['betz_limit_w']:.3f} W")

        self.perf_result_labels["tsr_target"].config(text=f"TSR target (heuristic): {est['tsr_target']:.2f}")
        self.perf_result_labels["tsr_actual"].config(text=f"TSR actual (after RPM cap): {est['tsr_actual']:.2f}")
        self.perf_result_labels["cp"].config(text=f"Cp heuristic / used: {est['cp_heuristic']:.2f} / {est['cp_used']:.2f}")

        self.perf_result_labels["rpm_pred"].config(text=f"Predicted RPM (from TSR): {est['rpm_pred']:.1f} RPM")
        self.perf_result_labels["rpm_used"].config(text=f"RPM used (generator-capped): {est['rpm_used']:.1f} RPM")
        self.perf_result_labels["voltage"].config(text=f"Estimated generator voltage: {est['gen_voltage_est_v']:.3f} V")

        self.perf_result_labels["rotor_power"].config(text=f"Estimated rotor power (Cp·Pwind): {est['rotor_power_est_w']:.3f} W")
        self.perf_result_labels["elec_power"].config(text=f"Estimated electrical power: {est['elec_power_est_w']:.3f} W")
        self.perf_result_labels["joules_30s"].config(text=f"Estimated Joules in 30 s: {est['joules_30s_est']:.3f} J")

        if est["warnings"]:
            self.perf_result_labels["perf_warnings"].config(
                text="Notes: " + " | ".join(est["warnings"]),
                foreground="#92400e"
            )
        else:
            self.perf_result_labels["perf_warnings"].config(
                text="Notes: none",
                foreground="#166534"
            )

    # -----------------------------
    # Preview rendering
    # -----------------------------
    def _draw_preview(self):
        self._redraw_after_id = None  # clear debounce token
        self.canvas.delete("all")

        try:
            pts_mm, meta = self._build_blade_polygon_mm()
        except Exception as e:
            self.status_var.set(f"Geometry error: {e}")
            return

        self._update_geometry_info(meta)
        self._update_performance_panel()

        w = max(1, self.canvas.winfo_width())
        h = max(1, self.canvas.winfo_height())
        margin = 40

        xs = [p[0] for p in pts_mm]
        ys = [p[1] for p in pts_mm]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        geom_w = max_x - min_x
        geom_h = max_y - min_y

        if geom_w <= 0 or geom_h <= 0:
            return

        scale_x = (w - 2 * margin) / geom_w
        scale_y = (h - 2 * margin) / geom_h
        scale = min(scale_x, scale_y)

        def to_screen(pt):
            x, y = pt
            sx = margin + (x - min_x) * scale
            sy = h - margin - (y - min_y) * scale
            return sx, sy

        self._draw_grid(min_x, max_x, min_y, max_y, scale, margin, w, h)

        if self.vars["show_centerline"].get():
            x0, y0 = to_screen((0.0, min_y - 5))
            x1, y1 = to_screen((0.0, max_y + 5))
            self.canvas.create_line(x0, y0, x1, y1, dash=(4, 4), fill="#888888")

        flat = []
        for pt in pts_mm:
            flat.extend(to_screen(pt))
        self.canvas.create_polygon(flat, fill="#dbeafe", outline="#1d4ed8", width=2, smooth=False)

        if self.vars["show_dims"].get():
            self._draw_dimensions(to_screen, meta)

        self.canvas.create_text(
            10, 10, anchor="nw",
            text="Preview (auto-fit, screen not to scale)",
            fill="#333333", font=("Segoe UI", 10, "bold")
        )

        try:
            est = self.estimate_wind_performance()
            overlay = (
                f"{int(est['blade_count'])} blades | TSR {est['tsr_target']:.2f}/{est['tsr_actual']:.2f} | "
                f"RPM {est['rpm_used']:.0f} | V~{est['gen_voltage_est_v']:.2f} | "
                f"J/30s~{est['joules_30s_est']:.2f}"
            )
            self.canvas.create_text(
                10, 30, anchor="nw", text=overlay, fill="#111827", font=("Segoe UI", 9)
            )
        except Exception:
            pass

        self.status_var.set("Preview and estimates updated.")

    def _draw_grid(self, min_x, max_x, min_y, max_y, scale, margin, canvas_w, canvas_h):
        candidate_steps = [5, 10, 20, 25, 50, 100, 200]
        step = 50
        for s in candidate_steps:
            if s * scale >= 25:
                step = s
                break

        def x_to_s(x):
            return margin + (x - min_x) * scale

        def y_to_s(y):
            return canvas_h - margin - (y - min_y) * scale

        gx_start = math.floor(min_x / step) * step
        gx_end = math.ceil(max_x / step) * step
        x = gx_start
        while x <= gx_end + 1e-9:
            sx = x_to_s(x)
            is_major = abs(x) < 1e-9
            self.canvas.create_line(
                sx, margin, sx, canvas_h - margin,
                fill="#e6e6e6" if not is_major else "#d0d0d0"
            )
            x += step

        gy_start = math.floor(min_y / step) * step
        gy_end = math.ceil(max_y / step) * step
        y = gy_start
        while y <= gy_end + 1e-9:
            sy = y_to_s(y)
            is_major = abs(y) < 1e-9
            self.canvas.create_line(
                margin, sy, canvas_w - margin, sy,
                fill="#efefef" if not is_major else "#d0d0d0"
            )
            y += step

    def _draw_dimensions(self, to_screen, meta):
        p = meta["used_params"]
        L = p["blade_length_mm"]
        root_w = p["root_width_mm"]
        sq = MOUNT_SQUARE_MM

        y_dim = 8
        xL, y1 = to_screen((-root_w / 2.0, y_dim))
        xR, y2 = to_screen((root_w / 2.0, y_dim))
        self.canvas.create_line(xL, y1, xR, y2, fill="#111")
        self.canvas.create_text((xL + xR) / 2, y1 - 10, text=f"Root width: {root_w:.1f} mm", fill="#111")

        x_dim = max(root_w / 2.0, sq / 2.0) + 20
        x0, y0 = to_screen((x_dim, 0))
        x1, y1 = to_screen((x_dim, L))
        self.canvas.create_line(x0, y0, x1, y1, fill="#111")
        self.canvas.create_text(x0 + 55, (y0 + y1) / 2, text=f"Blade length: {L:.1f} mm", angle=90, fill="#111")

        sx0, sy0 = to_screen((-sq / 2, -sq))
        sx1, sy1 = to_screen((sq / 2, 0))
        self.canvas.create_text(
            (sx0 + sx1) / 2, sy0 + 14,
            text=f"Mount square: {sq:.1f} x {sq:.1f} mm",
            fill="#111"
        )

    def _update_geometry_info(self, meta):
        tip_w = meta["tip_width_mm"]
        taper_run = meta["taper_run_mm"]
        warnings = meta["warnings"]

        self.geom_info_labels["tip_width"].config(text=f"Tip shoulder width: {tip_w:.1f} mm")
        self.geom_info_labels["taper_run"].config(text=f"Taper run length: {taper_run:.1f} mm")
        if warnings:
            self.geom_info_labels["warnings"].config(
                text="Warnings: " + " | ".join(warnings),
                foreground="#b45309"
            )
        else:
            self.geom_info_labels["warnings"].config(text="Warnings: none", foreground="#15803d")

    # -----------------------------
    # SVG export
    # -----------------------------
    def export_svg(self):
        pts_mm, meta = self._build_blade_polygon_mm()

        xs = [p[0] for p in pts_mm]
        ys = [p[1] for p in pts_mm]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)

        margin_mm = 5.0
        vb_x = min_x - margin_mm
        vb_y = -(max_y + margin_mm)  # flip y
        vb_w = (max_x - min_x) + 2 * margin_mm
        vb_h = (max_y - min_y) + 2 * margin_mm

        svg_points = [(x, -y) for (x, y) in pts_mm]
        points_str = " ".join(f"{x:.3f},{y:.3f}" for x, y in svg_points)

        p = meta["used_params"]
        root_w = p["root_width_mm"]
        L = p["blade_length_mm"]
        sq = MOUNT_SQUARE_MM

        try:
            est = self.estimate_wind_performance()
            perf_comment = (
                f"PerfEst: blades={est['blade_count']}, TSR_target={est['tsr_target']:.2f}, "
                f"RPM_used={est['rpm_used']:.1f}, V_est={est['gen_voltage_est_v']:.3f}, "
                f"J30s_est={est['joules_30s_est']:.3f}"
            )
        except Exception:
            perf_comment = "PerfEst unavailable"

        svg = f'''<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<svg
    xmlns="http://www.w3.org/2000/svg"
    width="{vb_w:.3f}mm"
    height="{vb_h:.3f}mm"
    viewBox="{vb_x:.3f} {vb_y:.3f} {vb_w:.3f} {vb_h:.3f}">
  <title>Symmetrical Taper Wind Blade</title>
  <desc>Units in millimeters. Includes fixed 2x2 inch (50.8 mm) mounting square below root.</desc>
  <!-- {perf_comment} -->

  <polygon points="{points_str}"
           fill="none"
           stroke="black"
           stroke-width="0.25" />

  <line x1="0" y1="{-(L + 10):.3f}" x2="0" y2="{(sq + 10):.3f}"
        stroke="black" stroke-width="0.1" stroke-dasharray="1.2,1.2" />

  <text x="{vb_x + 1:.3f}" y="{vb_y + vb_h - 1.5:.3f}"
        font-size="2.5" fill="black">
    BladeLen={p["blade_length_mm"]:.1f}mm, RootW={root_w:.1f}mm, RootStraight={p["root_straight_mm"]:.1f}mm,
    TaperAngle={p["taper_angle_deg"]:.1f}deg/side, TipCurve={p["tip_curve_height_mm"]:.1f}mm, MountSquare={sq:.1f}mm
  </text>
</svg>
'''

        path = filedialog.asksaveasfilename(
            title="Export Blade SVG",
            defaultextension=".svg",
            filetypes=[("SVG files", "*.svg"), ("All files", "*.*")]
        )
        if not path:
            self.status_var.set("Export cancelled.")
            return

        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(svg)
            self.status_var.set(f"Exported SVG: {path}")
            messagebox.showinfo("Export Complete", f"SVG exported successfully:\n{path}")
        except Exception as e:
            self.status_var.set(f"Export failed: {e}")
            messagebox.showerror("Export Failed", str(e))

    # -----------------------------
    # Comparison / reporting
    # -----------------------------
    def show_blade_count_comparison(self):
        try:
            rows = [self.estimate_wind_performance(blade_count=n) for n in range(1, 13)]
        except Exception as e:
            messagebox.showerror("Comparison Error", str(e))
            return

        win = tk.Toplevel(self.root)
        win.title("Theoretical Comparison: 1–12 Blades")
        win.geometry("1180x560")

        top = ttk.Frame(win, padding=8)
        top.pack(fill="both", expand=True)

        ttk.Label(
            top,
            text="Theoretical comparison (heuristic TSR/Cp + generator cap + tunnel blockage awareness)",
            font=("Segoe UI", 11, "bold")
        ).pack(anchor="w", pady=(0, 6))

        columns = ("blades", "tsr_tgt", "tsr_act", "cp", "rpm_pred", "rpm_used", "v_est", "p_elec", "j30", "notes")
        tree = ttk.Treeview(top, columns=columns, show="headings", height=16)
        tree.pack(fill="both", expand=True, side="left")

        headings = {
            "blades": "Blades",
            "tsr_tgt": "TSR Target",
            "tsr_act": "TSR Actual",
            "cp": "Cp",
            "rpm_pred": "RPM Pred",
            "rpm_used": "RPM Used",
            "v_est": "V Est (V)",
            "p_elec": "Elec P (W)",
            "j30": "J in 30s",
            "notes": "Notes"
        }
        widths = {
            "blades": 60, "tsr_tgt": 85, "tsr_act": 85, "cp": 60,
            "rpm_pred": 95, "rpm_used": 95, "v_est": 90, "p_elec": 95, "j30": 90, "notes": 470
        }

        for col in columns:
            tree.heading(col, text=headings[col])
            tree.column(col, width=widths[col], anchor="center" if col != "notes" else "w")

        scroll = ttk.Scrollbar(top, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")

        for est in rows:
            notes = "; ".join(est["warnings"][:2])  # keep row readable
            tree.insert("", "end", values=(
                est["blade_count"],
                f"{est['tsr_target']:.2f}",
                f"{est['tsr_actual']:.2f}",
                f"{est['cp_used']:.2f}",
                f"{est['rpm_pred']:.0f}",
                f"{est['rpm_used']:.0f}",
                f"{est['gen_voltage_est_v']:.2f}",
                f"{est['elec_power_est_w']:.3f}",
                f"{est['joules_30s_est']:.2f}",
                notes
            ))

        best = max(rows, key=lambda r: r["joules_30s_est"])
        footer = ttk.Label(
            win,
            text=(
                f"Highest estimated Joules/30s in this heuristic sweep: "
                f"{best['blade_count']} blades → {best['joules_30s_est']:.2f} J "
                f"(RPM used {best['rpm_used']:.0f}, V~{best['gen_voltage_est_v']:.2f})"
            ),
            padding=(8, 6)
        )
        footer.pack(fill="x")

    def copy_performance_summary(self):
        try:
            est = self.estimate_wind_performance()
        except Exception as e:
            messagebox.showerror("Copy Error", str(e))
            return

        summary = self._build_performance_summary_text(est)
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(summary)
            self.status_var.set("Performance summary copied to clipboard.")
        except Exception as e:
            messagebox.showerror("Clipboard Error", str(e))

    def _build_performance_summary_text(self, est=None):
        if est is None:
            est = self.estimate_wind_performance()
        lines = [
            "Symmetrical Taper Wind Blade - Performance Summary (Theoretical)",
            "-" * 62,
            f"Blade length: {float(self.vars['blade_length_mm'].get()):.1f} mm",
            f"Root width: {float(self.vars['root_width_mm'].get()):.1f} mm",
            f"Root straight length: {float(self.vars['root_straight_mm'].get()):.1f} mm",
            f"Taper angle (per side): {float(self.vars['taper_angle_deg'].get()):.1f} deg",
            f"Tip curve height: {float(self.vars['tip_curve_height_mm'].get()):.1f} mm",
            f"Blade count: {est['blade_count']}",
            "",
            f"Wind speed: {float(self.vars['wind_speed_mps'].get()):.2f} m/s",
            f"Tunnel: {float(self.vars['tunnel_width_in'].get()):.1f} x {float(self.vars['tunnel_height_in'].get()):.1f} in",
            f"Air density: {float(self.vars['air_density'].get()):.3f} kg/m^3",
            f"System efficiency assumption: {float(self.vars['system_efficiency_pct'].get()):.1f}%",
            f"Load resistance: {float(self.vars['load_resistance_ohm'].get()):.2f} ohm",
            f"Generator model: 0-{float(self.vars['generator_max_v'].get()):.1f} V, max {float(self.vars['generator_max_rpm'].get()):.0f} RPM",
            "",
            f"Effective radius: {est['radius_m']:.4f} m",
            f"Rotor swept area: {est['rotor_area_m2']:.4f} m^2",
            f"Tunnel area: {est['tunnel_area_m2']:.4f} m^2",
            f"Blockage ratio: {est['blockage_ratio']*100:.2f}%",
            "",
            f"Wind power in swept area: {est['wind_power_w']:.3f} W",
            f"Betz limit: {est['betz_limit_w']:.3f} W",
            f"TSR target / actual: {est['tsr_target']:.2f} / {est['tsr_actual']:.2f}",
            f"Cp heuristic / used: {est['cp_heuristic']:.2f} / {est['cp_used']:.2f}",
            f"RPM predicted / used: {est['rpm_pred']:.1f} / {est['rpm_used']:.1f}",
            f"Estimated generator voltage: {est['gen_voltage_est_v']:.3f} V",
            f"Estimated rotor power: {est['rotor_power_est_w']:.3f} W",
            f"Estimated electrical power: {est['elec_power_est_w']:.3f} W",
            f"Estimated Joules in 30s: {est['joules_30s_est']:.3f} J",
        ]
        if est["warnings"]:
            lines.append("")
            lines.append("Notes / Warnings:")
            for w in est["warnings"]:
                lines.append(f"- {w}")
        return "\n".join(lines)

    # -----------------------------
    # Reset
    # -----------------------------
    def reset_defaults(self):
        # Geometry
        self.vars["blade_length_mm"].set(457.2)
        self.vars["root_width_mm"].set(70.0)
        self.vars["root_straight_mm"].set(60.0)
        self.vars["taper_angle_deg"].set(3.5)
        self.vars["tip_curve_height_mm"].set(25.0)
        self.vars["curve_segments"].set(24)

        # Preview
        self.vars["show_dims"].set(True)
        self.vars["show_centerline"].set(True)

        # Performance defaults
        self.vars["wind_speed_mps"].set(4.0)
        self.vars["blade_count"].set(3)
        self.vars["air_density"].set(1.225)
        self.vars["system_efficiency_pct"].set(55.0)
        self.vars["load_resistance_ohm"].set(30.0)
        self.vars["tunnel_width_in"].set(48.0)
        self.vars["tunnel_height_in"].set(48.0)
        self.vars["generator_max_rpm"].set(4500.0)
        self.vars["generator_max_v"].set(10.0)
        self.vars["use_hub_radius_offset"].set(False)
        self.vars["hub_radius_mm"].set(0.0)

        self._schedule_redraw()
        self.status_var.set("Defaults restored.")


def main():
    root = tk.Tk()
    try:
        style = ttk.Style(root)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
    except Exception:
        pass

    BladeDesignerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()