# Working on KidWind

Each app under `apps/` owns its runtime, assets, configuration, and tests. Keep changes within the affected app when practical. Run tests from the app directory so `main.py` and `app.py` resolve to the intended app.

| App | Setup and verification |
| --- | --- |
| Wager Game | Create an app-local Python 3.10+ venv, install `requirements-test.txt`, and run `python -m unittest discover -s tests`. Launch with `python main.py`, then open `/host` on port 8000. |
| Quiz | Use Python 3.10+. Run `python -m unittest discover -s tests`. Launch with `python app.py` on port 5000. |
| Blade Designer | Use Python 3.10+ with Tk. Run `python -m unittest discover -s tests` on a desktop or with `xvfb-run -a`. Launch with `python main.py`. |
| Joule Meter and Wireless Scope | Compile with Arduino CLI for `arduino:renesas_uno:unor4wifi`. For Wireless Scope, copy its example header into a local `arduino_secrets.h` before compiling. Hardware checks require a board and a calibrated load setup. |

When changing shared launch scripts, documentation links, or CI, verify each affected app. Keep local secrets, test-generated assets, student results, and persisted sessions out of Git. Use synthetic data in automated tests. Update the app guide when setup, settings, or launch behavior changes.
