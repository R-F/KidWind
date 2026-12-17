# KidWind

KidWind classroom tools for wind farm planning, timed wager games, diagnostic quizzes, wind turbine blade design, and Arduino-based voltage and energy measurement.

| Project | How it works | Quick start |
| --- | --- | --- |
| [Wind Farm Challenge](apps/wind-farm-challenge/README.md) | Student companies design fictional wind farms, vote on competing proposals, and respond to events and community hearings. | Install app requirements, then run `python apps/wind-farm-challenge/main.py`. Open `http://localhost:8001/host`. |
| [Wager Game](apps/wager-game/README.md) | A host opens wagering and timed quiz rounds. Students join over the local network, wager from their balance, and receive scores when the host reveals the answer. | Install the app's requirements, then run `python apps/wager-game/main.py`. Open `http://localhost:8000/host`. |
| [Knowledge Quiz](apps/quiz/README.md) | Each attempt draws 10 questions from a 30-question bank and shuffles the choices. The app grades answers and gives teachers a results dashboard and CSV export. | Run `python apps/quiz/app.py`. Open `http://localhost:5000/`. |
| [Wind Blade Designer](apps/wind-blade-designer/README.md) | Adjust a symmetric blade in a live preview, compare theoretical performance across blade counts, and export a full-scale SVG. | Run `python apps/wind-blade-designer/main.py` with Tkinter installed. |
| [KidWind Joule Meter](apps/kidwind-joule-meter/README.md) | An Arduino creates its own Wi-Fi network and serves a voltage display and 30-second energy measurement. | Upload the sketch to an Arduino UNO R4 WiFi, then join `KidWind_JouleMeter`. |
| [Wireless Scope](apps/wireless-scope/README.md) | An Arduino joins an existing Wi-Fi network and serves a live voltage graph and 30-second energy capture with adjustable load resistance. | Configure Wi-Fi, upload the sketch, and open the IP shown in Serial Monitor. |
| [Visual Tachometer & Energy Estimator](apps/visual-tachometer/README.md) | Live camera rotor RPM and estimated generator power and energy, with manual mode and CSV export. | Open the app in Acode or serve its folder on localhost/HTTPS. |

## Python setup

Use Python 3.10 or later. The Quiz uses the standard library, and the Blade Designer requires Tkinter and a graphical desktop. For Wager Game setup on macOS or Linux, run the following from the repository root.

```bash
cd apps/wager-game
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

In Windows PowerShell, run one of these from the repository root. Each sets up an app-local virtual environment.

```powershell
.\scripts\start-app.ps1 -App wager-game
.\scripts\start-app.ps1 -App quiz
.\scripts\start-app.ps1 -App wind-blade-designer
```

For the classroom web apps, give students the host computer's LAN IP and the app's port. The default ports are 8001 for Wind Farm Challenge, 8000 for Wager Game and 5000 for the quiz. Each app's guide explains how to change its port and PIN.

## RPM and source history

The original supplied archive contained no standalone RPM calculator. The new Visual Tachometer PWA measures rotor speed optically and estimates generator output. The Blade Designer estimates RPM from wind speed, rotor radius, and target tip-speed ratio. The Arduino sketches measure voltage and energy.

See the [migration report](docs/migration-report.md) for version selections and recovery paths, and the [validation report](docs/validation-report.md) for test results and hardware checks.
