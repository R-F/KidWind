# KidWind Knowledge Quiz

A browser-based diagnostic quiz with student feedback, a teacher results dashboard, and CSV export.

## Setup and launch

Use Python 3.10 or later. The Quiz uses only the standard library. On macOS or Linux, run from the repository root:

```bash
cd apps/quiz
python -m venv .venv
.venv/bin/python app.py
```

In PowerShell, run `.\scripts\start-app.ps1 -App quiz` from the repository root. Open `http://localhost:5000/` and give students the LAN URL printed in the terminal. The app listens on all interfaces. Set `KIDWIND_QUIZ_PORT` to override port 5000.


## Student workflow

Enter a name and answer 10 questions sampled from the 30-question bank. Questions appear in bank order and answer choices are shuffled for each attempt. The browser cookie identifies the saved attempt, so refreshing with the same cookie preserves its question set and option order. Submit to see a score and explanations. The form submits displayed choice letters and the server looks them up in that attempt’s saved choice order.

## Teacher workflow and settings

Set the teacher PIN before launching on a classroom network. In PowerShell use `$env:KIDWIND_PIN = "replace-with-your-pin"`. In macOS or Linux shells, set `export KIDWIND_PIN="replace-with-your-pin"` before launching. Open `http://localhost:5000/results` and enter the PIN to view results and topic gaps or download the CSV. The development default is `wind`. The PIN is carried in the URL over local HTTP, so use a trusted network.

Edit `QUESTION_BANK` in [app.py](app.py) to update questions. Startup checks unique IDs, four choices per question, a single correct choice, and that the correct choice is never uniquely longest.

## Data and limits

The app writes attempts to `data/attempts.json` next to the app, regardless of where it is launched. Keep this file and exported results out of Git. To clear results, stop the server and back up the JSON before removing it. Existing quiz pages from before the migration must be refreshed before submitting because the form now sends displayed letters. Run one server process per results file.

Names are self-reported. A different browser, deleted cookies, or a completed attempt lets a student start another attempt. Use the quiz for classroom diagnostics where those identity and retake limits are acceptable.

## Tests

From this app directory, run `python -m unittest discover -s tests`. The tests use temporary data and an ephemeral HTTP port.
