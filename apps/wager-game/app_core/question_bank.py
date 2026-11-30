import json
import random
import re
import string
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class QuestionValidationError(ValueError):
    """Raised when config/questions.json cannot be normalized safely."""


TRUE_FALSE_VALUES = {
    "true": "True",
    "false": "False",
}


class QuestionBank:
    """Loads and normalizes question JSON into a stable internal schema.

    Supported JSON shapes:
    - multiple choice: choices + correct_choice_id, or choices + correct_answer
    - true/false: type=true_false + answer/correct_answer
    - short answer/text: type=short_answer/text + accepted_answers or correct_answer
    - numeric: type=numeric + answer/correct_answer + optional tolerance

    Existing KidWind-style question files remain valid.
    """

    def __init__(self, path: Path):
        self.path = path
        self.metadata: Dict[str, Any] = {}
        self.questions: List[Dict[str, Any]] = self._load(path)
        self.by_id: Dict[str, Dict[str, Any]] = {q["id"]: q for q in self.questions}

    def _load(self, path: Path) -> List[Dict[str, Any]]:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)

        if isinstance(raw, dict) and isinstance(raw.get("questions"), list):
            self.metadata = {
                "name": str(raw.get("name") or raw.get("title") or "").strip(),
                "description": str(raw.get("description") or "").strip(),
                "version": str(raw.get("version") or "").strip(),
            }
            raw = raw["questions"]
        elif not isinstance(raw, list):
            raise QuestionValidationError("Question pack must contain a list of question objects or an object with a questions list.")

        normalized = [self._normalize_question(q, idx) for idx, q in enumerate(raw, start=1)]
        ids = [q["id"] for q in normalized]
        duplicates = sorted({qid for qid in ids if ids.count(qid) > 1})
        if duplicates:
            raise QuestionValidationError(f"Duplicate question IDs found: {', '.join(duplicates)}")
        if not normalized:
            raise QuestionValidationError("questions.json must contain at least one question.")
        return normalized

    def _normalize_question(self, raw: Dict[str, Any], index: int) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raise QuestionValidationError(f"Question #{index} must be an object.")

        qid = str(raw.get("id") or f"q_{index:03d}").strip()
        if not qid:
            raise QuestionValidationError(f"Question #{index} is missing a valid id.")

        text = str(raw.get("question") or raw.get("text") or raw.get("prompt") or "").strip()
        if not text:
            raise QuestionValidationError(f"Question {qid} is missing question/text/prompt.")

        qtype = str(raw.get("type") or "").strip().lower().replace("-", "_")
        has_choices = bool(raw.get("choices"))
        if not qtype:
            qtype = "multiple_choice" if has_choices else "short_answer"
        if qtype in {"mc", "choice", "multiple-choice"}:
            qtype = "multiple_choice"
        if qtype in {"text", "free_response", "free-response", "shortanswer"}:
            qtype = "short_answer"
        if qtype in {"tf", "boolean", "truefalse", "true_false"}:
            qtype = "true_false"

        base = {
            "id": qid,
            "type": qtype,
            "difficulty": str(raw.get("difficulty", "")).strip(),
            "category": str(raw.get("category", "")).strip(),
            "question": text,
            "explanation": str(raw.get("explanation", "")).strip(),
        }

        if qtype == "true_false":
            answer = self._first_present(raw, ["correct_answer", "answer", "correct"])
            if answer is None:
                raise QuestionValidationError(f"True/false question {qid} needs answer or correct_answer.")
            answer_key = str(answer).strip().lower()
            if answer_key not in TRUE_FALSE_VALUES:
                raise QuestionValidationError(f"True/false question {qid} answer must be true or false.")
            base.update(
                {
                    "type": "multiple_choice",
                    "choices": [{"id": "true", "text": "True"}, {"id": "false", "text": "False"}],
                    "correct_choice_id": answer_key,
                    "correct_answer": TRUE_FALSE_VALUES[answer_key],
                    "input_mode": "choice",
                }
            )
            return base

        if qtype == "multiple_choice":
            choices = self._normalize_choices(raw.get("choices"), qid)
            correct_id = self._resolve_correct_choice_id(raw, choices, qid)
            correct_text = next(c["text"] for c in choices if c["id"] == correct_id)
            base.update(
                {
                    "choices": choices,
                    "correct_choice_id": correct_id,
                    "correct_answer": correct_text,
                    "input_mode": "choice",
                }
            )
            return base

        if qtype == "numeric":
            answer = self._first_present(raw, ["correct_answer", "answer", "value"])
            if answer is None:
                raise QuestionValidationError(f"Numeric question {qid} needs answer or correct_answer.")
            try:
                correct_value = float(answer)
                tolerance = float(raw.get("tolerance", 0))
            except Exception as exc:
                raise QuestionValidationError(f"Numeric question {qid} has an invalid answer/tolerance.") from exc
            base.update(
                {
                    "correct_value": correct_value,
                    "tolerance": tolerance,
                    "correct_answer": str(raw.get("correct_answer", raw.get("answer", answer))),
                    "input_mode": "numeric",
                }
            )
            return base

        if qtype in {"short_answer", "text"}:
            accepted = raw.get("accepted_answers") or raw.get("answers")
            if accepted is None:
                single = self._first_present(raw, ["correct_answer", "answer"])
                accepted = [single] if single is not None else []
            if isinstance(accepted, (str, int, float)):
                accepted = [accepted]
            accepted = [str(a).strip() for a in accepted if str(a).strip()]
            if not accepted:
                raise QuestionValidationError(f"Short-answer question {qid} needs accepted_answers or correct_answer.")
            base.update(
                {
                    "accepted_answers": accepted,
                    "case_sensitive": bool(raw.get("case_sensitive", False)),
                    "correct_answer": str(raw.get("correct_answer") or accepted[0]),
                    "input_mode": "text",
                }
            )
            return base

        raise QuestionValidationError(
            f"Question {qid} has unsupported type '{qtype}'. Use multiple_choice, true_false, short_answer, or numeric."
        )

    def _normalize_choices(self, raw_choices: Any, qid: str) -> List[Dict[str, str]]:
        if not isinstance(raw_choices, list) or len(raw_choices) < 2:
            raise QuestionValidationError(f"Multiple-choice question {qid} needs at least two choices.")
        normalized = []
        for idx, item in enumerate(raw_choices):
            default_id = string.ascii_lowercase[idx] if idx < 26 else str(idx + 1)
            if isinstance(item, dict):
                choice_id = str(item.get("id") or item.get("key") or default_id).strip()
                text = str(item.get("text") or item.get("answer") or item.get("label") or "").strip()
            else:
                choice_id = default_id
                text = str(item).strip()
            if not choice_id or not text:
                raise QuestionValidationError(f"Question {qid} has a choice with missing id/text.")
            normalized.append({"id": choice_id, "text": text})
        ids = [c["id"] for c in normalized]
        if len(ids) != len(set(ids)):
            raise QuestionValidationError(f"Question {qid} has duplicate choice IDs.")
        return normalized

    def _resolve_correct_choice_id(self, raw: Dict[str, Any], choices: List[Dict[str, str]], qid: str) -> str:
        supplied = self._first_present(raw, ["correct_choice_id", "correct_id", "answer_id"])
        ids = {c["id"] for c in choices}
        if supplied is not None and str(supplied).strip() in ids:
            return str(supplied).strip()

        answer = self._first_present(raw, ["correct_answer", "answer", "correct"])
        if answer is not None:
            answer_text = str(answer).strip()
            for c in choices:
                if c["id"] == answer_text or c["text"].strip().lower() == answer_text.lower():
                    return c["id"]

        raise QuestionValidationError(
            f"Multiple-choice question {qid} needs correct_choice_id or a correct_answer matching a choice."
        )

    def _first_present(self, data: Dict[str, Any], keys: Iterable[str]) -> Optional[Any]:
        for key in keys:
            if key in data and data[key] is not None:
                return data[key]
        return None

    def ids(self) -> List[str]:
        return [q["id"] for q in self.questions]

    def has(self, qid: str) -> bool:
        return qid in self.by_id

    def get(self, qid: Optional[str]) -> Optional[Dict[str, Any]]:
        return self.by_id.get(qid or "")

    def uses_choices(self, question: Dict[str, Any]) -> bool:
        return question.get("input_mode") == "choice"

    def choice_ids(self, question: Dict[str, Any], shuffle: bool) -> List[str]:
        ids = [choice["id"] for choice in question.get("choices", [])]
        if shuffle:
            random.shuffle(ids)
        return ids

    def player_payload(self, question: Dict[str, Any], choice_order: Optional[List[str]] = None) -> Dict[str, Any]:
        payload = {
            "id": question["id"],
            "type": question["type"],
            "input_mode": question.get("input_mode", "choice"),
            "difficulty": question.get("difficulty", ""),
            "category": question.get("category", ""),
            "text": question["question"],
        }
        if self.uses_choices(question):
            choices_by_id = {c["id"]: c for c in question.get("choices", [])}
            order = choice_order or list(choices_by_id)
            payload["choices"] = [{"id": cid, "text": choices_by_id[cid]["text"]} for cid in order if cid in choices_by_id]
        return payload

    def host_payload(self, question: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not question:
            return None
        payload = {
            "id": question["id"],
            "type": question["type"],
            "input_mode": question.get("input_mode", "choice"),
            "difficulty": question.get("difficulty", ""),
            "category": question.get("category", ""),
            "text": question["question"],
            "correct_answer": self.correct_answer_display(question),
            "explanation": question.get("explanation", ""),
        }
        if self.uses_choices(question):
            payload["choices"] = question.get("choices", [])
            payload["correct_choice_id"] = question.get("correct_choice_id")
        return payload

    def is_valid_submission(self, question: Dict[str, Any], submitted: Any) -> bool:
        if submitted is None or str(submitted).strip() == "":
            return False
        if self.uses_choices(question):
            return str(submitted) in {c["id"] for c in question.get("choices", [])}
        if question.get("input_mode") == "numeric":
            try:
                float(str(submitted).strip())
                return True
            except Exception:
                return False
        return True

    def is_correct(self, question: Dict[str, Any], submitted: Any) -> bool:
        if not self.is_valid_submission(question, submitted):
            return False
        if self.uses_choices(question):
            return str(submitted) == str(question.get("correct_choice_id"))
        if question.get("input_mode") == "numeric":
            return abs(float(submitted) - float(question["correct_value"])) <= float(question.get("tolerance", 0))
        submitted_text = self._normalize_answer(str(submitted), question.get("case_sensitive", False))
        return any(
            self._normalize_answer(answer, question.get("case_sensitive", False)) == submitted_text
            for answer in question.get("accepted_answers", [])
        )

    def selected_answer_display(self, question: Dict[str, Any], submitted: Any) -> str:
        if submitted is None:
            return ""
        if self.uses_choices(question):
            return next((c["text"] for c in question.get("choices", []) if c["id"] == submitted), str(submitted))
        return str(submitted)

    def correct_answer_display(self, question: Dict[str, Any]) -> str:
        return str(question.get("correct_answer", ""))

    def _normalize_answer(self, value: str, case_sensitive: bool) -> str:
        value = re.sub(r"\s+", " ", value.strip())
        return value if case_sensitive else value.lower()
