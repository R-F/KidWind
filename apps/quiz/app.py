#!/usr/bin/env python3
"""
KidWind Knowledge Quiz Web App - Version 3

Features:
- 30-question technical pool
- Students receive 10 randomly selected questions per attempt
- Refreshing the page keeps the same active attempt, question set, and answer order
- Answer choices are randomized per attempt
- Only student name is collected
- Teacher results page with CSV export and gap tracker
- No external packages required

Run:
    python app.py

Teacher results:
    http://YOUR-IP:5000/results?pin=wind
"""

from __future__ import annotations

import csv
import html
import json
import os
import random
import secrets
import socket
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from threading import RLock
from typing import Any
from urllib.parse import parse_qs, urlparse

HOST = "0.0.0.0"
PORT = int(os.environ.get("KIDWIND_QUIZ_PORT", "5000"))
TEACHER_PIN = os.environ.get("KIDWIND_PIN", "wind")
QUESTIONS_PER_ATTEMPT = 10
APP_TITLE = "KidWind Knowledge Diagnostic Quiz"
DATA_DIR = Path(__file__).resolve().parent / "data"
ATTEMPTS_FILE = DATA_DIR / "attempts.json"
COOKIE_NAME = "kidwind_attempt_id"
ATTEMPTS_LOCK = RLock()

# Question format:
# id: stable ID used for result tracking
# category: diagnostic grouping
# prompt: displayed question
# choices: list of {"text": ..., "correct": bool}
# explanation: short teacher/student feedback after grading
QUESTION_BANK: list[dict[str, Any]] = [
    {
        "id": "Q01",
        "category": "Ohm's Law",
        "prompt": "A KidWind generator is connected to a 30 Ω load and produces 6.0 V across the load. What current flows through the load?",
        "choices": [
            {"text": "0.20 A", "correct": True},
            {"text": "0.20 Ω", "correct": False},
            {"text": "5.0 A", "correct": False},
            {"text": "180 V", "correct": False},
        ],
        "explanation": "Use I = V/R. 6.0 V ÷ 30 Ω = 0.20 A.",
    },
    {
        "id": "Q02",
        "category": "Power",
        "prompt": "A turbine produces 6.0 V across a 30 Ω resistor. What electrical power is delivered to the resistor?",
        "choices": [
            {"text": "1.2 W", "correct": True},
            {"text": "0.20 W", "correct": False},
            {"text": "36 W", "correct": False},
            {"text": "180 W", "correct": False},
        ],
        "explanation": "Use P = V²/R. 6.0² ÷ 30 = 1.2 W.",
    },
    {
        "id": "Q03",
        "category": "Energy",
        "prompt": "If a turbine averages 1.2 W for a 30 second test, about how much energy does it produce?",
        "choices": [
            {"text": "36 J", "correct": True},
            {"text": "0.04 J", "correct": False},
            {"text": "1.2 J", "correct": False},
            {"text": "360 J", "correct": False},
        ],
        "explanation": "Energy = power × time. 1.2 W × 30 s = 36 J.",
    },
    {
        "id": "Q04",
        "category": "Resistance",
        "prompt": "During testing, a load has 0.50 A flowing through it while the voltage across it is 15 V. What is the resistance?",
        "choices": [
            {"text": "30 Ω", "correct": True},
            {"text": "7.5 Ω", "correct": False},
            {"text": "15.5 Ω", "correct": False},
            {"text": "45 Ω", "correct": False},
        ],
        "explanation": "Use R = V/I. 15 V ÷ 0.50 A = 30 Ω.",
    },
    {
        "id": "Q05",
        "category": "Loaded Testing",
        "prompt": "Why is voltage measured under a load more useful than open-circuit voltage for predicting KidWind energy score?",
        "choices": [
            {"text": "It shows useful current flow", "correct": True},
            {"text": "It shows voltage without current", "correct": False},
            {"text": "It removes drivetrain losses", "correct": False},
            {"text": "It proves blade balance only", "correct": False},
        ],
        "explanation": "A load allows current to flow, so voltage under load can be used to calculate useful power and energy.",
    },
    {
        "id": "Q06",
        "category": "Power",
        "prompt": "A turbine produces 3.0 V across a 30 Ω load. What is the power output?",
        "choices": [
            {"text": "0.30 W", "correct": True},
            {"text": "0.10 W", "correct": False},
            {"text": "3.0 W", "correct": False},
            {"text": "90 W", "correct": False},
        ],
        "explanation": "Use P = V²/R. 3.0² ÷ 30 = 0.30 W.",
    },
    {
        "id": "Q07",
        "category": "Energy",
        "prompt": "A turbine produces 0.30 W for 40 seconds. How much energy is produced?",
        "choices": [
            {"text": "12 J", "correct": True},
            {"text": "0.75 J", "correct": False},
            {"text": "40.3 J", "correct": False},
            {"text": "1200 J", "correct": False},
        ],
        "explanation": "Energy = power × time. 0.30 W × 40 s = 12 J.",
    },
    {
        "id": "Q08",
        "category": "Current Limit",
        "prompt": "A data logger can safely measure up to 1.0 A. With a 30 Ω load, what voltage would create exactly 1.0 A?",
        "choices": [
            {"text": "30 V", "correct": True},
            {"text": "1 V", "correct": False},
            {"text": "29 V", "correct": False},
            {"text": "31 V", "correct": False},
        ],
        "explanation": "Use V = I × R. 1.0 A × 30 Ω = 30 V.",
    },
    {
        "id": "Q09",
        "category": "Circuit Wiring",
        "prompt": "To measure voltage across a load resistor, where should the voltmeter leads be connected?",
        "choices": [
            {"text": "Across the resistor", "correct": True},
            {"text": "In series before it", "correct": False},
            {"text": "Only on one wire", "correct": False},
            {"text": "Across the tower", "correct": False},
        ],
        "explanation": "Voltage is measured across a component, while current is measured in series.",
    },
    {
        "id": "Q10",
        "category": "Circuit Wiring",
        "prompt": "To measure current through the load, where should an ammeter be placed?",
        "choices": [
            {"text": "In series", "correct": True},
            {"text": "In parallel", "correct": False},
            {"text": "Across the blades", "correct": False},
            {"text": "Across the hub", "correct": False},
        ],
        "explanation": "Current meters must be placed in series so the current flows through the meter.",
    },
    {
        "id": "Q11",
        "category": "Energy vs Power",
        "prompt": "Which statement best explains the difference between power and energy?",
        "choices": [
            {"text": "Power is a rate; energy is total", "correct": True},
            {"text": "Power is stored; energy is speed", "correct": False},
            {"text": "Power is voltage only", "correct": False},
            {"text": "Energy is resistance only", "correct": False},
        ],
        "explanation": "Power is the rate of energy transfer. Energy is accumulated over time.",
    },
    {
        "id": "Q12",
        "category": "Energy vs Power",
        "prompt": "Two turbines both average 2 W. Turbine A runs for 30 s and Turbine B runs for 60 s. Which produces more energy?",
        "choices": [
            {"text": "B, twice as much", "correct": True},
            {"text": "A, twice as much", "correct": False},
            {"text": "They are equal", "correct": False},
            {"text": "Cannot be known", "correct": False},
        ],
        "explanation": "Energy depends on both power and time. Twice the time at the same power gives twice the energy.",
    },
    {
        "id": "Q13",
        "category": "Load Matching",
        "prompt": "Only the load resistance is changed between trials at the same wind speed. Which result best suggests the new load is better matched to the turbine?",
        "choices": [
            {"text": "Higher average watts", "correct": True},
            {"text": "Higher no-load volts", "correct": False},
            {"text": "Lower rotor diameter", "correct": False},
            {"text": "Lower test duration", "correct": False},
        ],
        "explanation": "A better load match should increase useful power delivered to the load, not just open-circuit voltage.",
    },
    {
        "id": "Q14",
        "category": "Transmission",
        "prompt": "Why do power lines often transmit electricity at very high voltage?",
        "choices": [
            {"text": "To reduce current losses", "correct": True},
            {"text": "To reduce voltage fluctuation", "correct": False},
            {"text": "To store extra energy", "correct": False},
            {"text": "To remove every transformer", "correct": False},
        ],
        "explanation": "For the same power, higher voltage means lower current. Lower current reduces I²R line losses.",
    },
    {
        "id": "Q15",
        "category": "Transmission",
        "prompt": "If current through a wire doubles while its resistance stays constant, what happens to heating loss in that wire?",
        "choices": [
            {"text": "It becomes four times larger", "correct": True},
            {"text": "It becomes eight times larger", "correct": False},
            {"text": "It stays exactly the same", "correct": False},
            {"text": "It becomes zero immediately", "correct": False},
        ],
        "explanation": "Heating loss follows P = I²R. Doubling current makes losses four times as large.",
    },
    {
        "id": "Q16",
        "category": "Generation",
        "prompt": "What is the main role of a generator in a wind turbine?",
        "choices": [
            {"text": "Convert rotation to electricity", "correct": True},
            {"text": "Convert electricity to rotation", "correct": False},
            {"text": "Measure voltage under load", "correct": False},
            {"text": "Block turbulent air only", "correct": False},
        ],
        "explanation": "The generator converts mechanical rotational energy into electrical energy.",
    },
    {
        "id": "Q17",
        "category": "Wind Power",
        "prompt": "Which of these factors changes the power available to a fixed-size rotor?",
        "choices": [
            {"text": "Wind speed", "correct": True},
            {"text": "Wire color", "correct": False},
            {"text": "Tower paint", "correct": False},
            {"text": "Team name", "correct": False},
        ],
        "explanation": "Power in wind is proportional to the cube of wind speed, so speed has a very large effect.",
    },
    {
        "id": "Q18",
        "category": "Wind Power",
        "prompt": "If wind speed doubles while air density and swept area stay constant, how does available wind power change?",
        "choices": [
            {"text": "It becomes eight times larger", "correct": True},
            {"text": "It becomes two times larger", "correct": False},
            {"text": "It becomes four times larger", "correct": False},
            {"text": "It becomes sixteen times larger", "correct": False},
        ],
        "explanation": "Wind power scales with speed cubed. 2³ = 8.",
    },
    {
        "id": "Q19",
        "category": "Blade Design",
        "prompt": "Why can too much blade pitch reduce turbine performance?",
        "choices": [
            {"text": "It can stall airflow", "correct": True},
            {"text": "It removes the load", "correct": False},
            {"text": "It lowers air density", "correct": False},
            {"text": "It creates DC only", "correct": False},
        ],
        "explanation": "Excessive pitch can cause airflow separation and stall, reducing lift and useful torque.",
    },
    {
        "id": "Q20",
        "category": "Gear Ratios",
        "prompt": "A 4:1 speed-increasing gear train has an input shaft at 500 RPM. Ignoring losses, what is the output speed?",
        "choices": [
            {"text": "2000 RPM", "correct": True},
            {"text": "125 RPM", "correct": False},
            {"text": "2000 W", "correct": False},
            {"text": "500 RPM output", "correct": False},
        ],
        "explanation": "A 4:1 speed increase gives 500 RPM × 4 = 2000 RPM before losses.",
    },
    {
        "id": "Q21",
        "category": "Gear Ratios",
        "prompt": "Why can adding more gear stages sometimes reduce total energy output?",
        "choices": [
            {"text": "Each stage adds losses", "correct": True},
            {"text": "Each stage removes all friction", "correct": False},
            {"text": "It stops DC output", "correct": False},
            {"text": "It lowers wind speed", "correct": False},
        ],
        "explanation": "More gear stages can add friction, misalignment, and startup load even if they increase RPM.",
    },
    {
        "id": "Q22",
        "category": "Friction",
        "prompt": "Which change most directly reduces mechanical loss in a turbine drivetrain?",
        "choices": [
            {"text": "Align shafts and bearings", "correct": True},
            {"text": "Add bearings without alignment", "correct": False},
            {"text": "Use thinner wires only", "correct": False},
            {"text": "Increase tower wobble", "correct": False},
        ],
        "explanation": "Good shaft and bearing alignment reduces rubbing, vibration, and wasted mechanical energy.",
    },
    {
        "id": "Q23",
        "category": "Storage",
        "prompt": "What problem does electrical storage help solve for wind and solar power?",
        "choices": [
            {"text": "Variable generation", "correct": True},
            {"text": "Voltage direction changes", "correct": False},
            {"text": "Blade airfoil restrictions", "correct": False},
            {"text": "Wire polarity labels", "correct": False},
        ],
        "explanation": "Storage can save energy when production is high and release it when production is low.",
    },
    {
        "id": "Q24",
        "category": "Microgrids",
        "prompt": "What control capability is characteristic of a microgrid?",
        "choices": [
            {"text": "It can manage local sources", "correct": True},
            {"text": "It can replace every load", "correct": False},
            {"text": "It uses no wires or controls", "correct": False},
            {"text": "It blocks all batteries", "correct": False},
        ],
        "explanation": "A microgrid can coordinate local generation, storage, and loads, sometimes operating independently.",
    },
    {
        "id": "Q25",
        "category": "Distributed Generation",
        "prompt": "Which example is distributed generation?",
        "choices": [
            {"text": "Rooftop solar at a school", "correct": True},
            {"text": "Only a wall outlet", "correct": False},
            {"text": "A battery with no charger", "correct": False},
            {"text": "A disconnected light", "correct": False},
        ],
        "explanation": "Distributed generation is electricity produced near where it is used, such as rooftop solar.",
    },
    {
        "id": "Q26",
        "category": "Grid Reliability",
        "prompt": "Why do grid operators need forecasts for wind and solar generation?",
        "choices": [
            {"text": "To balance supply and demand", "correct": True},
            {"text": "To erase transmission losses", "correct": False},
            {"text": "To remove all substations", "correct": False},
            {"text": "To stop Ohm's Law", "correct": False},
        ],
        "explanation": "Electric supply and demand must be balanced continuously, so variable resources require forecasting.",
    },
    {
        "id": "Q27",
        "category": "Local Impacts",
        "prompt": "Which is a realistic local concern about wind farm development?",
        "choices": [
            {"text": "Wildlife and siting impacts", "correct": True},
            {"text": "Voltage and current impacts", "correct": False},
            {"text": "Towers create fossil fuel", "correct": False},
            {"text": "Blades consume voltage", "correct": False},
        ],
        "explanation": "Wind projects can have local siting, visual, wildlife, noise, land-use, and community impacts.",
    },
    {
        "id": "Q28",
        "category": "Local Impacts",
        "prompt": "Which action best reduces community conflict around a new clean energy project?",
        "choices": [
            {"text": "Early local engagement", "correct": True},
            {"text": "Final-hour outreach meeting", "correct": False},
            {"text": "Ignore landowner concerns", "correct": False},
            {"text": "Skip safety review", "correct": False},
        ],
        "explanation": "Early engagement, transparency, fair siting, and mitigation planning can reduce conflict.",
    },
    {
        "id": "Q29",
        "category": "Careers",
        "prompt": "Which career task is most directly tied to improving turbine blade shape?",
        "choices": [
            {"text": "Aerodynamic design", "correct": True},
            {"text": "Electrical billing design", "correct": False},
            {"text": "Ticket sales planning", "correct": False},
            {"text": "Mascot design review", "correct": False},
        ],
        "explanation": "Aerodynamics, mechanical engineering, materials science, and testing all help improve blades.",
    },
    {
        "id": "Q30",
        "category": "Careers",
        "prompt": "A technician checks turbine sensors, vibration, and electrical output. What work area does this best describe?",
        "choices": [
            {"text": "Operations and maintenance", "correct": True},
            {"text": "Construction scheduling only", "correct": False},
            {"text": "Graphic design only", "correct": False},
            {"text": "Payroll auditing only", "correct": False},
        ],
        "explanation": "Operations and maintenance workers keep energy systems safe, reliable, and productive.",
    },
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def local_ip() -> str:
    """Best-effort LAN IP discovery without sending data."""
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def load_attempts() -> dict[str, Any]:
    with ATTEMPTS_LOCK:
        if not ATTEMPTS_FILE.exists():
            return {}
        try:
            return json.loads(ATTEMPTS_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            backup = ATTEMPTS_FILE.with_suffix(".broken.json")
            ATTEMPTS_FILE.rename(backup)
            return {}


def save_attempts(attempts: dict[str, Any]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    temp = ATTEMPTS_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps(attempts, indent=2), encoding="utf-8")
    temp.replace(ATTEMPTS_FILE)


def question_by_id(qid: str) -> dict[str, Any]:
    for q in QUESTION_BANK:
        if q["id"] == qid:
            return q
    raise KeyError(qid)


def validate_question_bank() -> None:
    ids = [q["id"] for q in QUESTION_BANK]
    if len(set(ids)) != len(ids):
        raise SystemExit("Question bank contains duplicate question IDs.")
    if len(QUESTION_BANK) < QUESTIONS_PER_ATTEMPT:
        raise SystemExit("Question bank is smaller than QUESTIONS_PER_ATTEMPT.")

    problems: list[str] = []
    for q in QUESTION_BANK:
        correct = [i for i, c in enumerate(q["choices"]) if c.get("correct")]
        if len(correct) != 1:
            problems.append(f"{q['id']}: must have exactly one correct answer")
            continue
        correct_index = correct[0]
        lengths = [len(c["text"]) for c in q["choices"]]
        max_len = max(lengths)
        correct_is_unique_longest = lengths[correct_index] == max_len and lengths.count(max_len) == 1
        if correct_is_unique_longest:
            problems.append(f"{q['id']}: correct answer is uniquely the longest option")
        if len(q["choices"]) != 4:
            problems.append(f"{q['id']}: must have exactly four answer choices")
    if problems:
        joined = "\n - ".join(problems)
        raise SystemExit(f"Question bank validation failed:\n - {joined}")


def create_attempt(student_name: str) -> dict[str, Any]:
    # Random sample, then sorted by original pool order to keep screen order stable and teacher-readable.
    selected = random.sample(QUESTION_BANK, QUESTIONS_PER_ATTEMPT)
    bank_order = {q["id"]: i for i, q in enumerate(QUESTION_BANK)}
    selected_ids = sorted([q["id"] for q in selected], key=lambda qid: bank_order[qid])

    choice_orders: dict[str, list[int]] = {}
    for qid in selected_ids:
        q = question_by_id(qid)
        order = list(range(len(q["choices"])))
        random.shuffle(order)
        choice_orders[qid] = order

    return {
        "attempt_id": secrets.token_urlsafe(18),
        "student_name": student_name.strip(),
        "started_at": now_iso(),
        "submitted_at": None,
        "question_ids": selected_ids,
        "choice_orders": choice_orders,
        "answers": {},
        "score": None,
        "submitted": False,
    }


def grade_attempt(attempt: dict[str, Any], submitted_answers: dict[str, str]) -> tuple[int, list[dict[str, Any]]]:
    score = 0
    details: list[dict[str, Any]] = []
    clean_answers: dict[str, int | None] = {}

    for qid in attempt["question_ids"]:
        q = question_by_id(qid)
        correct_index = next(i for i, c in enumerate(q["choices"]) if c["correct"])
        raw = submitted_answers.get(f"q_{qid}", "")
        selected_index = None
        if raw in ("A", "B", "C", "D"):
            selected_index = attempt["choice_orders"][qid]["ABCD".index(raw)]

        is_correct = selected_index == correct_index
        if is_correct:
            score += 1
        clean_answers[qid] = selected_index
        details.append(
            {
                "qid": qid,
                "category": q["category"],
                "prompt": q["prompt"],
                "selected": selected_index,
                "selected_text": q["choices"][selected_index]["text"] if selected_index is not None else "No answer selected",
                "correct": correct_index,
                "correct_text": q["choices"][correct_index]["text"],
                "is_correct": is_correct,
                "explanation": q["explanation"],
            }
        )
    attempt["answers"] = clean_answers
    attempt["score"] = score
    attempt["submitted"] = True
    attempt["submitted_at"] = now_iso()
    return score, details


BASE_CSS = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: Arial, Helvetica, sans-serif;
  background: #f5f7fb;
  color: #172033;
}
header {
  background: #10243e;
  color: white;
  padding: 22px 28px;
}
header h1 { margin: 0; font-size: 1.55rem; }
header p { margin: 6px 0 0; color: #d8e2f1; }
main { max-width: 980px; margin: 24px auto; padding: 0 18px 36px; }
.card {
  background: white;
  border: 1px solid #dce3ee;
  border-radius: 14px;
  box-shadow: 0 4px 14px rgba(10, 25, 45, .06);
  padding: 22px;
  margin-bottom: 18px;
}
.notice {
  border-left: 5px solid #445b78;
  background: #eef3f8;
  padding: 12px 14px;
  border-radius: 8px;
  margin: 14px 0;
}
.question-title { font-weight: 700; margin-bottom: 10px; }
.category { color: #52627a; font-size: .92rem; margin-bottom: 8px; }
.choice { display: block; padding: 10px 12px; margin: 8px 0; border: 1px solid #dce3ee; border-radius: 10px; }
.choice:hover { background: #f5f8fc; }
input[type="text"], input[type="password"] {
  width: 100%; max-width: 420px; padding: 11px 12px;
  border: 1px solid #b8c4d4; border-radius: 10px; font-size: 1rem;
}
button, .button {
  display: inline-block;
  background: #10243e;
  color: white;
  border: 0;
  border-radius: 10px;
  padding: 11px 16px;
  font-size: 1rem;
  cursor: pointer;
  text-decoration: none;
}
button:hover, .button:hover { background: #183858; }
.secondary { background: #5a6778; }
.good { color: #0a6a32; font-weight: 700; }
.bad { color: #a12424; font-weight: 700; }
table { width: 100%; border-collapse: collapse; background: white; }
th, td { padding: 9px 10px; border-bottom: 1px solid #dce3ee; text-align: left; vertical-align: top; }
th { background: #eef3f8; font-weight: 700; }
.small { font-size: .90rem; color: #52627a; }
.actions { display: flex; gap: 10px; flex-wrap: wrap; align-items: center; margin-top: 16px; }
.score { font-size: 1.4rem; font-weight: 700; }
.footer-note { color: #52627a; font-size: .9rem; margin-top: 18px; }
@media print {
  header, .actions, .no-print { display: none; }
  main { margin: 0; max-width: none; }
  .card { box-shadow: none; break-inside: avoid; }
}
"""


def page(title: str, body: str) -> bytes:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <h1>{esc(APP_TITLE)}</h1>
    <p>10-question randomized diagnostic from a 30-question pool</p>
  </header>
  <main>{body}</main>
</body>
</html>""".encode("utf-8")


class QuizHandler(BaseHTTPRequestHandler):
    server_version = "KidWindQuiz/3.0"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/":
            self.show_home()
        elif path == "/quiz":
            self.show_quiz()
        elif path == "/results":
            self.show_results(params)
        elif path == "/results.csv":
            self.export_csv(params)
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/start":
            self.start_quiz()
        elif parsed.path == "/submit":
            self.submit_quiz()
        else:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def read_form(self) -> dict[str, str]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8")
        parsed = parse_qs(raw, keep_blank_values=True)
        return {k: v[-1] for k, v in parsed.items()}

    def send_html(self, content: bytes, status: int = 200, cookies: list[str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        if cookies:
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(content)

    def redirect(self, location: str, cookies: list[str] | None = None) -> None:
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        if cookies:
            for cookie in cookies:
                self.send_header("Set-Cookie", cookie)
        self.end_headers()

    def get_cookie_attempt_id(self) -> str | None:
        cookie_header = self.headers.get("Cookie", "")
        if not cookie_header:
            return None
        cookie = SimpleCookie(cookie_header)
        if COOKIE_NAME in cookie:
            return cookie[COOKIE_NAME].value
        return None

    def active_attempt(self) -> tuple[str | None, dict[str, Any] | None, dict[str, Any]]:
        attempts = load_attempts()
        aid = self.get_cookie_attempt_id()
        if aid and aid in attempts and not attempts[aid].get("submitted"):
            return aid, attempts[aid], attempts
        return None, None, attempts

    def show_home(self) -> None:
        aid, attempt, _ = self.active_attempt()
        continue_block = ""
        if aid and attempt:
            continue_block = f"""
            <div class="notice">
              <strong>Active quiz found.</strong> Refreshing or returning to this page will not generate a new question set until this attempt is submitted.<br>
              Student: {esc(attempt['student_name'])}
              <div class="actions"><a class="button secondary" href="/quiz">Continue current quiz</a></div>
            </div>
            """

        body = f"""
        <section class="card">
          <h2>Start Quiz</h2>
          <p>Enter your name to begin. Each attempt receives 10 questions randomly selected from a 30-question pool.</p>
          {continue_block}
          <form method="post" action="/start" autocomplete="off">
            <label for="student_name"><strong>Student name</strong></label><br><br>
            <input id="student_name" name="student_name" type="text" required maxlength="80" placeholder="First and last name">
            <div class="actions"><button type="submit">Start Quiz</button></div>
          </form>
          <p class="footer-note">Teacher results: <code>/results?pin=wind</code>. The PIN can be changed with the <code>KIDWIND_PIN</code> environment variable.</p>
        </section>
        """
        self.send_html(page("Start Quiz", body))

    def start_quiz(self) -> None:
        form = self.read_form()
        student_name = form.get("student_name", "").strip()
        if not student_name:
            self.send_html(page("Name required", "<section class='card'><h2>Name required</h2><p>Please enter a student name.</p><a class='button' href='/'>Back</a></section>"), status=400)
            return

        cookie = None
        with ATTEMPTS_LOCK:
            _, attempt, attempts = self.active_attempt()
            if attempt is None:
                attempt = create_attempt(student_name)
                aid = attempt["attempt_id"]
                attempts[aid] = attempt
                save_attempts(attempts)
                cookie = f"{COOKIE_NAME}={aid}; Path=/; HttpOnly; SameSite=Lax"
        self.redirect("/quiz", cookies=[cookie] if cookie else None)


    def show_quiz(self) -> None:
        aid, attempt, _ = self.active_attempt()
        if not aid or not attempt:
            self.redirect("/")
            return

        pieces = [
            f"""
            <section class="card">
              <h2>Quiz for {esc(attempt['student_name'])}</h2>
              <p class="small">Your questions and answer order are locked for this attempt. Refreshing the page will keep the same quiz.</p>
            </section>
            <form method="post" action="/submit">
            """
        ]
        for display_num, qid in enumerate(attempt["question_ids"], start=1):
            q = question_by_id(qid)
            pieces.append("<section class='card'>")
            pieces.append(f"<div class='category'>{esc(q['category'])}</div>")
            pieces.append(f"<div class='question-title'>{display_num}. {esc(q['prompt'])}</div>")
            for letter, choice_index in zip("ABCD", attempt["choice_orders"][qid]):
                choice = q["choices"][choice_index]
                pieces.append(
                    f"""
                    <label class="choice">
                      <input type="radio" name="q_{esc(qid)}" value="{letter}" required>
                      <strong>{letter}.</strong> {esc(choice['text'])}
                    </label>
                    """
                )
            pieces.append("</section>")
        pieces.append("<div class='actions'><button type='submit'>Submit Quiz</button></div></form>")
        self.send_html(page("Quiz", "\n".join(pieces)))

    def submit_quiz(self) -> None:
        form = self.read_form()
        with ATTEMPTS_LOCK:
            aid, attempt, attempts = self.active_attempt()
            if aid and attempt:
                _, details = grade_attempt(attempt, form)
                attempts[aid] = attempt
                save_attempts(attempts)
        if attempt:
            self.send_html(page("Quiz Results", render_student_results(attempt, details)))
        else:
            self.redirect("/")


    def show_results(self, params: dict[str, list[str]]) -> None:
        pin = params.get("pin", [""])[0]
        if pin != TEACHER_PIN:
            body = """
            <section class="card">
              <h2>Teacher PIN required</h2>
              <form method="get" action="/results">
                <input type="password" name="pin" placeholder="Teacher PIN" required>
                <div class="actions"><button type="submit">View Results</button></div>
              </form>
            </section>
            """
            self.send_html(page("Teacher Results", body), status=HTTPStatus.UNAUTHORIZED)
            return
        attempts = load_attempts()
        self.send_html(page("Teacher Results", render_teacher_results(attempts)))

    def export_csv(self, params: dict[str, list[str]]) -> None:
        pin = params.get("pin", [""])[0]
        if pin != TEACHER_PIN:
            self.send_error(HTTPStatus.UNAUTHORIZED, "Teacher PIN required")
            return
        attempts = load_attempts()
        csv_text = build_csv(attempts)
        data = csv_text.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header("Content-Disposition", "attachment; filename=kidwind_quiz_results.csv")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_request(self, code="-", size="-") -> None:
        self.log_message("%s %s %s", self.command, urlparse(self.path).path, code)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Cleaner console logging.
        sys.stderr.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))


def render_student_results(attempt: dict[str, Any], details: list[dict[str, Any]]) -> str:
    total = len(attempt["question_ids"])
    percent = round((attempt["score"] / total) * 100)
    missed_categories = sorted({d["category"] for d in details if not d["is_correct"]})
    if missed_categories:
        gap_text = ", ".join(esc(c) for c in missed_categories)
    else:
        gap_text = "No missed categories in this attempt."

    rows = []
    for i, d in enumerate(details, start=1):
        mark = "Correct" if d["is_correct"] else "Incorrect"
        klass = "good" if d["is_correct"] else "bad"
        rows.append(
            f"""
            <section class="card">
              <div class="category">{esc(d['category'])}</div>
              <div class="question-title">{i}. {esc(d['prompt'])}</div>
              <p><span class="{klass}">{mark}</span></p>
              <p><strong>Your answer:</strong> {esc(d['selected_text'])}</p>
              <p><strong>Correct answer:</strong> {esc(d['correct_text'])}</p>
              <p class="small"><strong>Why:</strong> {esc(d['explanation'])}</p>
            </section>
            """
        )

    return f"""
    <section class="card">
      <h2>Results for {esc(attempt['student_name'])}</h2>
      <p class="score">Score: {attempt['score']} / {total} ({percent}%)</p>
      <p><strong>Review focus:</strong> {gap_text}</p>
      <div class="actions no-print">
        <a class="button" href="/">Start another attempt</a>
        <button onclick="window.print()" type="button" class="secondary">Print Results</button>
      </div>
    </section>
    {''.join(rows)}
    """


def render_teacher_results(attempts: dict[str, Any]) -> str:
    submitted = [a for a in attempts.values() if a.get("submitted")]
    submitted.sort(key=lambda a: a.get("submitted_at") or "", reverse=True)

    total_attempts = len(submitted)
    avg = 0.0
    if submitted:
        avg = sum(a["score"] for a in submitted) / len(submitted)

    # Gap tracker by question and category.
    q_stats: dict[str, dict[str, Any]] = {}
    cat_stats: dict[str, dict[str, int]] = {}
    for a in submitted:
        for qid in a["question_ids"]:
            q = question_by_id(qid)
            correct_index = next(i for i, c in enumerate(q["choices"]) if c["correct"])
            selected = a.get("answers", {}).get(qid)
            is_correct = selected == correct_index
            s = q_stats.setdefault(qid, {"asked": 0, "missed": 0, "category": q["category"], "prompt": q["prompt"]})
            s["asked"] += 1
            if not is_correct:
                s["missed"] += 1
            c = cat_stats.setdefault(q["category"], {"asked": 0, "missed": 0})
            c["asked"] += 1
            if not is_correct:
                c["missed"] += 1

    summary_rows = []
    for cat, stats in sorted(cat_stats.items(), key=lambda item: (-item[1]["missed"], item[0])):
        miss_rate = (stats["missed"] / stats["asked"] * 100) if stats["asked"] else 0
        summary_rows.append(f"<tr><td>{esc(cat)}</td><td>{stats['asked']}</td><td>{stats['missed']}</td><td>{miss_rate:.0f}%</td></tr>")
    if not summary_rows:
        summary_rows.append("<tr><td colspan='4'>No submitted attempts yet.</td></tr>")

    gap_rows = []
    for qid, stats in sorted(q_stats.items(), key=lambda item: (-item[1]["missed"], -item[1]["asked"], item[0])):
        miss_rate = (stats["missed"] / stats["asked"] * 100) if stats["asked"] else 0
        gap_rows.append(
            f"<tr><td>{esc(qid)}</td><td>{esc(stats['category'])}</td><td>{stats['asked']}</td><td>{stats['missed']}</td><td>{miss_rate:.0f}%</td><td>{esc(stats['prompt'])}</td></tr>"
        )
    if not gap_rows:
        gap_rows.append("<tr><td colspan='6'>No submitted attempts yet.</td></tr>")

    attempt_rows = []
    for a in submitted:
        total = len(a["question_ids"])
        pct = round((a["score"] / total) * 100)
        attempt_rows.append(
            f"<tr><td>{esc(a['student_name'])}</td><td>{a['score']} / {total}</td><td>{pct}%</td><td>{esc(a.get('submitted_at', ''))}</td><td>{', '.join(esc(qid) for qid in a['question_ids'])}</td></tr>"
        )
    if not attempt_rows:
        attempt_rows.append("<tr><td colspan='5'>No submitted attempts yet.</td></tr>")

    return f"""
    <section class="card">
      <h2>Teacher Results</h2>
      <p><strong>Submitted attempts:</strong> {total_attempts}</p>
      <p><strong>Average score:</strong> {avg:.1f} / {QUESTIONS_PER_ATTEMPT}</p>
      <div class="actions">
        <a class="button" href="/results.csv?pin={esc(TEACHER_PIN)}">Download CSV</a>
        <button onclick="window.print()" type="button" class="secondary">Print</button>
      </div>
    </section>

    <section class="card">
      <h2>Category Gap Tracker</h2>
      <table><thead><tr><th>Category</th><th>Asked</th><th>Missed</th><th>Miss rate</th></tr></thead><tbody>{''.join(summary_rows)}</tbody></table>
    </section>

    <section class="card">
      <h2>Question Gap Tracker</h2>
      <table><thead><tr><th>ID</th><th>Category</th><th>Asked</th><th>Missed</th><th>Miss rate</th><th>Question</th></tr></thead><tbody>{''.join(gap_rows)}</tbody></table>
    </section>

    <section class="card">
      <h2>Submitted Attempts</h2>
      <table><thead><tr><th>Student</th><th>Score</th><th>Percent</th><th>Submitted</th><th>Question IDs</th></tr></thead><tbody>{''.join(attempt_rows)}</tbody></table>
    </section>
    """


def build_csv(attempts: dict[str, Any]) -> str:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow([
        "student_name",
        "started_at",
        "submitted_at",
        "score",
        "total",
        "percent",
        "question_id",
        "category",
        "correct",
        "selected_answer",
        "correct_answer",
        "prompt",
    ])
    for a in attempts.values():
        if not a.get("submitted"):
            continue
        total = len(a["question_ids"])
        pct = round((a["score"] / total) * 100, 1) if total else 0
        for qid in a["question_ids"]:
            q = question_by_id(qid)
            correct_index = next(i for i, c in enumerate(q["choices"]) if c["correct"])
            selected = a.get("answers", {}).get(qid)
            writer.writerow([
                a["student_name"],
                a.get("started_at", ""),
                a.get("submitted_at", ""),
                a.get("score", ""),
                total,
                pct,
                qid,
                q["category"],
                selected == correct_index,
                q["choices"][selected]["text"] if isinstance(selected, int) else "",
                q["choices"][correct_index]["text"],
                q["prompt"],
            ])
    return out.getvalue()


def main() -> None:
    validate_question_bank()
    DATA_DIR.mkdir(exist_ok=True)
    ip = local_ip()
    print("KidWind Knowledge Quiz Web App - Version 3")
    print(f"Student URL:  http://{ip}:{PORT}")
    print(f"Teacher URL:  http://{ip}:{PORT}/results")
    print("Press Ctrl+C to stop the server.")
    server = ThreadingHTTPServer((HOST, PORT), QuizHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()
