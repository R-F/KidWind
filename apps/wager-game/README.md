# Wager Game

A browser-based classroom game with host controls, student screens, WebSocket updates, and SQLite state persistence.

## Setup and launch

Use Python 3.10 or later. From the repository root on macOS or Linux:

```bash
cd apps/wager-game
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python main.py
```

In Windows PowerShell, run `.\scripts\start-app.ps1 -App wager-game` from the repository root.

Open `http://localhost:8000/host`. Students use `http://HOST-LAN-IP:8000/` from the same network or scan the host screen's join QR code. Set the `PORT` environment variable to change the port. Set `KIDWIND_WAGER_PIN` to override the bundled development PIN, `2468`.


## Play a round

1. Have students join by name. For a returning name, review the reconnect request before restoring the original seat.
2. Start wagering. Students enter a whole-dollar wager from $1 through the whole-dollar portion of their balance. Players below $1 can regain funds by answering a multiplication question.
3. Open the question to start the countdown. The server locks answers at the deadline. The host can also reveal early.
4. Reveal and score the question. Correct answers earn a speed-adjusted payout, while incorrect answers can lose the wager. Start another wagering round to continue.
5. When enabled, open the Power-Up Shop between rounds or from the lobby. Students buy effects with their current balances.

## Configure and maintain

- [Game settings](config/game_settings.json) controls the PIN, starting balance, timer, question count, shuffling, rescue behavior, and persistence. Change the PIN before classroom use on a trusted LAN.
- Use the host's **Question Pack** panel to switch packs. A switch resets the current game and saves the selection. Add custom packs under `config/question_packs/` using the [schema examples](config/question_schema_examples.json). Supported formats include multiple choice, true/false, short answer, and numeric answers with optional tolerance.
- Adjust labels and appearance with `config/ui_text.json` and `config/branding.json`. Set shop defaults in `config/powerups.json`.
- State and event history normally live in `data/game_state.db`. Back up the file before changing or resetting a session. Keep classroom databases out of Git.

## Operational limits

Run one server process per game on a trusted LAN. Host login uses a session cookie, and student seat URLs grant access to those seats. A server restart requires the host to log in again. When persistence is enabled, a round in progress resumes against the saved deadline. The supplied `wager_integer_only`, `lock_answers_automatically`, and `allow_join_after_game_start` keys are legacy settings. The current implementation always requires whole-dollar wagers, enforces the deadline, and permits new joins in progress.

## Tests

From this app directory, install `requirements-test.txt` into the virtual environment and run `python -m unittest discover -s tests` using that environment.
