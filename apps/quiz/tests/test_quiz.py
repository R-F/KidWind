import csv
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.cookiejar import CookieJar
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, build_opener
from unittest.mock import patch

import app


class QuizTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        data = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "data"
        stack.enter_context(patch.object(app, "DATA_DIR", data))
        stack.enter_context(patch.object(app, "ATTEMPTS_FILE", data / "attempts.json"))
        stack.enter_context(patch.object(app, "TEACHER_PIN", "test-pin"))
        server = stack.enter_context(app.ThreadingHTTPServer(("127.0.0.1", 0), app.QuizHandler))
        thread = Thread(target=server.serve_forever)
        thread.start()
        stack.callback(thread.join)
        stack.callback(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"

    def request(self, browser, path, data=None):
        payload = None if data is None else urlencode(data).encode()
        with browser.open(self.url + path, data=payload, timeout=5) as response:
            return response.read().decode()

    def test_refresh_grading_and_teacher_export(self):
        browser = build_opener(HTTPCookieProcessor(CookieJar()))
        app.validate_question_bank()
        self.assertEqual(len(app.QUESTION_BANK), 30)
        page = self.request(browser, "/start", {"student_name": "Synthetic Student"})
        self.assertEqual(page, self.request(browser, "/quiz"))
        self.assertEqual(page, self.request(browser, "/start", {"student_name": "Different Name"}))
        self.assertEqual(len(re.findall(r'type="radio" name="q_Q\d+" value="[ABCD]"', page)), 40)

        attempt, = app.load_attempts().values()
        self.assertEqual(len(set(attempt["question_ids"])), 10)
        answers = {}
        for qid in attempt["question_ids"]:
            question = app.question_by_id(qid)
            correct = next(i for i, choice in enumerate(question["choices"]) if choice["correct"])
            answers[f"q_{qid}"] = "ABCD"[attempt["choice_orders"][qid].index(correct)]
        self.assertIn("Quiz Results", self.request(browser, "/submit", answers))
        self.assertEqual(app.load_attempts()[attempt["attempt_id"]]["score"], 10)
        self.assertNotIn('action="/submit"', self.request(browser, "/submit", answers))
        with self.assertRaises(HTTPError) as denied:
            self.request(browser, "/results.csv")
        self.assertEqual(denied.exception.code, 401)
        self.assertIn("Synthetic Student", self.request(browser, "/results?pin=test-pin"))
        report = list(csv.DictReader(self.request(browser, "/results.csv?pin=test-pin").splitlines()))
        self.assertTrue(report)

    def test_concurrent_students_keep_all_attempts(self):
        def start(index):
            browser = build_opener(HTTPCookieProcessor(CookieJar()))
            self.request(browser, "/start", {"student_name": f"Synthetic {index}"})

        with ThreadPoolExecutor(max_workers=6) as workers:
            list(workers.map(start, range(6)))
        self.assertEqual(len(app.load_attempts()), 6)
