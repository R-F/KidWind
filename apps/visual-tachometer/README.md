# Visual Tachometer & Energy Estimator (PWA)

Experimental, entirely client-side camera tachometer. No npm, server-side code, CDN or video storage. Designed for mobile Acode testing.

## Acode quick start

1. Pull the repository and open `apps/visual-tachometer/index.html` in Acode. Use its local preview server, preferably open the preview URL in Chrome (localhost or 127.0.0.1). Do not use a file:// URL or plain HTTP LAN IP for camera access. Allow camera permission. Some embedded WebViews do not expose camera permissions; Chrome is the fallback.
2. First choose Manual RPM, leave 100 RPM, 32:1, 30 ohms, 20 s warm-up and 30 s capture. Start test; expected energy is about 13.95 J at full coverage. Set warm-up 0 and duration 60 for about 27.9 J.
3. Stop the turbine. Put a bright saturated dot near one blade root, not at the center. Set the phone on a stand outside the tunnel, view the rotor face-on, remove other similarly colored objects from the marker path, and use bright steady lighting.
4. Start camera; tap hub center then the center of the colored dot. The camera status directly below the preview shows step 1/2 and then calibration complete with a dashed tracking ring. If calibration fails, tap the dot again or use Reselect dot. Start timed test is directly below the preview, and blocking errors appear next to the button. Start turbine with actual electrical load connected. Check FPS, tracking, warnings. Start timed test. Export CSV. Manual mode is simulation; camera mode is optical measurement with theoretical electrical output.
5. Chrome may offer Add to Home Screen / Install. Service worker caches local assets when served from secure context. Offline operation and installation are device-dependent; reload after updates (cache version must be bumped for asset changes).

## Model and limits

Source: KidWind Wind Turbine and High Torque Generator Specifications, page 2 (standard motor curve). Rated 5.9 V; no-load 2,000 RPM, 0.011 A; stall 0.147 A. R=5.9/0.147=40.136 ohms; k=(5.9-0.011R)/2000=0.00272925 V/RPM. Generator RPM = rotor RPM times speed-increase ratio. Open voltage = k times generator RPM; I=Voc/(R+load); loaded voltage=I*load; P=I²*load. Energy uses trapezoidal integration of unsmoothed per-frame RPM-derived power over valid intervals only. Display uses a five-sample signed RPM average. Mean/peak RPM use displayed values. Defaults: 30 ohms, 32:1, 20 s warm-up, 30 s capture, 450 RPM expected upper bound. Set ratio 1 for direct drive. Calibration fields permit externally fitted k and R; no calibration fitting is included.

Motor data are not generator test data. Above 2,000 generator RPM the model is extrapolated, not a safe RPM limit. It neglects brush drop, temperature and individual variation; no maximum safe electrical/mechanical rating is known. Do not use as a safety instrument or substitute for a measured competition energy score.

Camera tracking uses connected-component tracking with adaptive hue, saturation and brightness matching in an annular ROI and angular displacement with actual media timestamps. A fixed hub and a single colored marker are required. It rejects sampling intervals at or above a half revolution at the configured expected max speed; a speed above the configured limit can still alias to a plausible reading. Low FPS, motion blur, rolling shutter, glare, perspective, occlusion or competing colors can produce wrong results. Lost frames are not filled; coverage is shown. Timing and integration use monotonic callback timestamps; tests pause neither wall clock nor warm-up when tracking is lost. Backgrounding may reduce coverage. CSV contains sampled values and a metadata header. No video, network upload, or persistent history. No verified camera FPS or physical accuracy yet.

## Tests

Run `node apps/visual-tachometer/model.test.js` from repo root (Node 18+). Also run `node apps/visual-tachometer/app.test.js` for the mocked camera and UI workflow regression. No dependencies. Model checks cover generator model, angle wrapping, direction, gap rejection, numerical integration, synthetic marker detection and loss. Physical validation: compare actual rotor RPM with the Arduino RPM counter and estimated energy against the 30-ohm Joule Meter at several speeds, then fit k/R if needed. Test camera permissions, installation and CSV export on Android/Acode.

## v0.1.1

Improves two-step calibration feedback and accepts less saturated, dark colored ink when it is distinguishable from the background. Samples a small patch rather than a single pixel, validates a candidate against the tapped location, and allows reselecting the marker. Start failures display beside the test button; no uncalibrated camera test is started. If upgrading from v0.1.0 in Acode/Chrome, reload twice or clear site data for the localhost origin if the old footer version remains.

## v0.1.2

Calibration learns the color, footprint and nearby material of the individual dot at the tapped location. It no longer rejects calibration simply because other similarly colored objects appear around the rotor. Consecutive live frames select a plausible connected component using marker size, radial location, surrounding color and recent angular motion. Ambiguous detections are excluded; v0.1.2 required reselecting after prolonged loss (superseded by v0.1.3). No image or video is stored. Synthetic clutter regression cases are included in model.test.js and app.test.js.

## v0.1.3

The tracker now resumes searching automatically after prolonged marker loss. It keeps several candidate trajectories, excludes persistently stationary lookalikes while tracking motion, and requires four consistent moving observations before restoring a lock (then a fresh frame for speed). It can recognize partially blended dot colors and elongated tangential shapes when the strict detector fails. Prediction is only used for candidate selection, never to fill missing RPM or energy. A long lost interval is excluded from coverage. The capture reports no valid measurement rather than 0 J if all intervals are missing. Candidate count, tracking state and FPS are included in CSV data to help diagnose physical testing. The live coverage indicator is near the Start button. Use bright, steady lighting and a distinctly colored dot closer to the hub (roughly one-third to one-half of rotor radius); make the marker large enough to remain visible. Camera blur and sampling aliasing still limit real measurement accuracy.
