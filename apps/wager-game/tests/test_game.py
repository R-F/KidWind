import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main as game
from app_core.storage import SnapshotStore


class GameTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory())
        store = SnapshotStore(Path(folder) / "game.db")
        stack.enter_context(patch.object(game, "store", store))
        stack.enter_context(patch.dict(game.settings, {
            "starting_money": 10.75,
            "question_timer_seconds": 1.0,
            "speed_multiplier_min": 2,
            "speed_multiplier_max": 2,
        }))
        stack.enter_context(patch.dict(game.os.environ, {"KIDWIND_WAGER_PIN": "test-pin"}))
        stack.enter_context(patch.object(game, "game_state", game.new_game_state()))

    def login(self, client):
        self.assertEqual(client.post("/api/host/action", json={"action": "start_wager"}).status_code, 401)
        self.assertEqual(client.post("/host-login", data={"pin": "wrong"}).status_code, 401)
        self.assertEqual(client.post("/host-login", data={"pin": "test-pin"}).status_code, 200)

    def test_round_and_reconnect(self):
        with TestClient(game.app) as client:
            self.login(client)
            self.assertEqual(client.get("/static/student.js").status_code, 200)
            self.assertTrue(client.get("/api/health").json()["ok"])
            self.assertEqual(client.get("/join-qr.png").headers["content-type"], "image/png")

            def action(name, expected=200, **data):
                response = client.post("/api/host/action", json={"action": name, **data})
                self.assertEqual(response.status_code, expected, response.text)

            def student(name):
                return client.post("/join", data={"name": name}, follow_redirects=False).headers["location"]

            first, second = student("Synthetic A"), student("Synthetic B")
            first_id, second_id = first.split("/")[-1], second.split("/")[-1]
            action("start_wager")
            for player_id, amount, expected in (
                (first_id, "1.5", 400), (first_id, 11, 400), (first_id, 5, 200), (second_id, 10, 200),
            ):
                response = client.post("/api/student/wager", json={"player_id": player_id, "amount": amount})
                self.assertEqual(response.status_code, expected, response.text)
            with (
                client.websocket_connect("/ws/host") as host,
                client.websocket_connect(f"/ws{first}") as a,
                client.websocket_connect(f"/ws{second}") as b,
            ):
                sockets = (host, a, b)

                def until(socket, phase):
                    for _ in range(10):
                        state = socket.receive_json()
                        if state["phase"] == phase:
                            return state
                    self.fail(f"No {phase} update")

                action("open_question")
                active = [until(socket, "answering") for socket in sockets]
                self.assertEqual(len({state["question_deadline_at_ms"] for state in active}), 1)
                question = game.current_question()
                correct = question["correct_choice_id"]
                response = client.post("/api/student/answer", json={"player_id": first_id, "answer": correct})
                self.assertEqual(response.status_code, 200, response.text)
                action("open_shop", expected=400)
                action("start_wager", expected=400)
                action("select_question_pack", expected=404, filename="missing.json")
                locked = [until(socket, "locked") for socket in sockets]
                self.assertIn("Answers are locked", locked[0]["last_host_message"])
                response = client.post("/api/student/answer", json={"player_id": second_id, "answer": correct})
                self.assertEqual(response.status_code, 400)
                action("reveal_score")
                self.assertEqual(until(a, "revealed")["player"]["balance"], 20.75)
                loser = until(b, "revealed")["player"]
                self.assertEqual(loser["balance"], 0.75)
                answer = loser["rescue_question"]["a"] * loser["rescue_question"]["b"]
                response = client.post("/api/student/rescue", json={"player_id": second_id, "answer": answer})
                self.assertEqual(response.json()["status"], "active")
                action("reveal_score", expected=400)
                action("start_wager")
                self.assertEqual(until(a, "wager")["player"]["balance"], 20.75)
            waiting = student("Synthetic A")
            token = waiting.rpartition("/")[2]
            self.assertEqual(client.get(f"/api/reconnect/{token}").json()["status"], "pending")
            action("approve_reconnect", token=token)
            self.assertEqual(client.get(f"/api/reconnect/{token}").json()["student_url"], first)
            self.assertEqual(game.store.load_latest()["players"][first_id]["balance"], 20.75)

    def test_expired_round_locks_on_restart(self):
        state = game.game_state
        state.update(phase="answering", current_question_id=state["question_order"][0],
                     question_deadline_at=time.time() - 5)
        game.store.save_latest(state)
        with patch.object(game, "game_state", game.store.load_latest()):
            with TestClient(game.app):
                self.assertEqual(game.game_state["phase"], "locked")
                self.assertEqual(game.store.load_latest()["phase"], "locked")

    def test_running_round_resumes_timer_on_restart(self):
        state = game.game_state
        state.update(phase="answering", current_question_id=state["question_order"][0],
                     question_deadline_at=time.time() + 0.4)
        with TestClient(game.app) as client:
            self.login(client)
            with client.websocket_connect("/ws/host") as host:
                states = [host.receive_json()]
                if states[0]["phase"] == "answering":
                    states.append(host.receive_json())
                self.assertEqual(states[-1]["phase"], "locked")
