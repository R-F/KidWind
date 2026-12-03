# Wind Farm Challenge

A host runs a Free Play wind farm challenge on a laptop. Students join from individual browsers, design and vote within their company, and respond to host-selected events. The classroom display opens separately at `/display`. Values are fictional dollars and energy points.

## Install and start

Requires Python 3.10+. Development validation used Python 3.12 on Linux. Install dependencies while internet is available. All classroom routes and assets run locally after installation.

Windows PowerShell, from this app directory:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

Linux or macOS, from this app directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

Enter a private host password at startup. Use the same password for `/host`. The six-digit room PIN grants student access only. Use `--port 8002` if 8001 is busy, `--local` for loopback-only practice, and `--address YOUR_WIFI_IPV4` to correct the published connection address when multiple adapters are active. Use one server process. See [sample configuration](config.example.json) for startup and room defaults.

## Classroom connection

Open `http://localhost:8001/host` on the laptop. Create a room and share the displayed Wi-Fi URL and PIN. Open the URL in Chromebook Chrome. Use the same browser profile to recover after refresh. If a student loses their cookie, select **Issue recovery code** under Attendance and share it privately. The student enters it under **Recover your identity**. Confirm and restore membership explicitly if marked absent.

On Windows, connect to a school-approved network and permit Python through Windows Defender Firewall for the authorized private profile if prompted. If loopback works but Chromebooks cannot connect, compare the displayed IPv4 address with Wi-Fi IPv4 from `ipconfig`, confirm matching network access, and ask school IT about peer isolation or classroom network policy. Keep the host laptop awake. Use paper plans if local connectivity fails. The app uses HTTP and expects a trusted classroom network. No router port forwarding is required.

## Recovery and tests

The database defaults to `data/wind.sqlite3` in this app. Use `--data` to select a private location. After restart, sign in again. Active rooms, timers and student cookies recover against the same database and URL. Stop the server before copying the database for backup. Keep backups and downloads private and delete them according to classroom policy. Finalize after debrief to remove temporary data from active storage. See [architecture](docs/ARCHITECTURE.md) for deletion limits.

```sh
python -m pip install -r requirements-test.txt
python -m unittest discover -s tests -v
python balance.py
```

- [Host guide](docs/HOST_GUIDE.md) and [student guide](docs/STUDENT_GUIDE.md)
- [Requirements](docs/REQUIREMENTS.md), [game rules](docs/GAME_RULES.md) and [scenario guide](docs/SCENARIO_GUIDE.md)
- [Testing and classroom checklist](docs/TESTING.md), [balance report](docs/BALANCE_REPORT.md) and [roadmap](docs/ROADMAP.md)
