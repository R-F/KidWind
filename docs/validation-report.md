# KidWind validation report

## Automated checks

All eight Python tests passed on Linux with Python 3.10.22 and 3.12.14 in separate virtual environments. Run each command from its app directory. The tests use synthetic names, temporary storage and, where applicable, loopback HTTP or a virtual X display.

| App | Command | Checks |
| --- | --- | --- |
| Wager Game | `python -m pip install -r requirements-test.txt` and `python -m unittest discover -s tests -v` | Three tests cover the host PIN, health and static routes, QR PNG, three WebSockets, decimal balances and wager limits, correct-answer payout, timeout loss, rescue, rejection of a second score, next round, reconnect approval, and SQLite writes. Rejected shop, wager and missing-pack actions leave the timer running. Restart tests cover future and expired deadlines. |
| Knowledge Quiz | `python -m pip install -r requirements.txt` and `python -m unittest discover -s tests -v` | Two HTTP tests cover a unique 10-of-30 selection, stable choices on refresh and repeat start, 40 displayed answer letters, grading against shuffled order, repeat-submit rejection, teacher authorization and CSV, and concurrent writes from six students. |
| Wind Blade Designer | `DISPLAY=:91 python -m unittest discover -s tests -v` with Xvfb already running on display 91 | Three Tk tests cover root window startup and preview, fixed 50.8 mm square, a 300 mm tapered blade with an odd segment setting, actual SVG file creation and dimensions, RPM and energy math, generator cap, zero and negative wind, and geometry clamps. The save-dialog destination was supplied by the test. |
| Joule Meter | `arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi apps/kidwind-joule-meter/KidWind-Joule-Meter` | Passed with Arduino CLI 1.6.0 and board core 1.6.0. Program storage 73,760 bytes. |
| Wireless Scope | `arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi apps/wireless-scope/Wireless-Scope` after copying the example header | Passed with Arduino CLI 1.6.0 and board core 1.6.0. Program storage 85,728 bytes. |
| Wireless Scope simulation | `g++ -std=c++11 -Wall -Wextra -Werror apps/wireless-scope/tests/measurement.cpp -o /tmp/kidwind-measurement` then `/tmp/kidwind-measurement` | Passed. Exercises the production parser with valid, empty, zero, negative, malformed, nonfinite and out-of-range resistance values. The synthetic constant-voltage capture crosses a microsecond counter wrap and samples late, then clips to 30 seconds and integrates to 36 J. |
| Workflow | `actionlint` | Passed static validation. The initial hosted blade check read the canvas before its scheduled redraw. The test now waits for a rendered polygon. See the pull request for the rerun. |

### Browser checks

Playwright 1.62.1 with Chromium 156 drove the apps from a separate working directory, using `PORT=18000 KIDWIND_WAGER_PIN=… python browser-smoke/wager-game/main.py` and `KIDWIND_QUIZ_PORT=15000 KIDWIND_PIN=… python browser-smoke/quiz/app.py`. The Wager Game used a four-second duration and starting balance of $10.75.

- **Wager Game passed.** Logged in as host, joined two independent student browsers, placed whole-dollar wagers with a $10 maximum, and opened a question. All three visible timers advanced and stayed within one displayed second of each other. Both students saw the locked state. The host revealed the question, then approved a rejoin to the original student seat.
- **Quiz passed.** Entered a name, refreshed to verify the same question and option order, submitted ten responses, authenticated to teacher results, and downloaded `kidwind_quiz_results.csv`.

### Calculation and question-bank review

- **Blade Designer.** A three-blade rotor with a 0.20 m blade and 0.05 m hub offset at 4 m/s gives a swept area of π/16 m². At target tip-speed ratio 5.5 the predicted speed is 840.338 RPM. A 900 RPM, 9 V generator assumption gives 8.403 V. With 1.2 kg/m³ air, 50% system efficiency and a 30 Ω load, the lower power constraint gives 47.501 J over 30 seconds. A 500 RPM generator limit caps the modeled speed. These checks test model arithmetic and scale. Physical turbine prediction accuracy requires wind-tunnel data.
- **Quiz.** Reviewed the 30 prompts and answer keys. Checked the numerical electrical questions against Ohm's law and `E = P × t`, the wind-speed question against the cube law, and the gear-ratio question against a fixed 4:1 speed increase. Clarified assumptions in Q13, Q15, Q17, Q18 and Q24. The bank includes distractors such as a power unit in the RPM question that can be ruled out by units alone. Eleven correct choices tie for longest, and nineteen are shorter. Both correct and incorrect options share markup. All correct choices were at bank index zero in the supplied source. The browser now sends shuffled display letters, and correct answers remain visible to anyone who reads the source bank.
- **Firmware.** With a calibrated 6 V across 30 Ω, the expected result is `6² ÷ 30 × 30 = 36 J`. With 0 V, the expected result is 0 J. The Joule Meter uses 20 Hz nominal sampling and the scope uses 200 Hz nominal integration sampling. The scope graph and browser polling operate at separate cadences.

## Checks requiring equipment or another environment

- Flash both sketches and open their web pages on a physical Arduino UNO R4 WiFi. Verify the Joule Meter access point and Wireless Scope static/DHCP modes from a separate device.
- Check zero input, a calibrated constant voltage, and a time-varying load. Confirm effective voltage calibration, sample cadence, locked resistance during capture, reset behavior, and the 30-second reading against a reference meter.
- Verify classroom LAN access and firewall behavior from a second physical device. Browser tests used independent Chromium contexts on a single Linux host.
- Run PowerShell and batch launchers on a physical Windows environment. Linux verification covered the equivalent Python commands and app-local venv setup.
- Wager Game checks cover the normal timed round and recovery path. The full combination of power-up interactions and extended classroom sessions remains to be exercised.
