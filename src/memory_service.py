"""사용자의 퀴즈 상태와 누적 학습 기록을 관리하는 모듈.

이 프로젝트에는 두 종류의 Memory가 있다.
- 대화 Memory: LangGraph checkpointer가 현재 대화 문맥을 기억한다.
- 학습 Memory: 이 파일의 LearningMemory가 선택 답안·점수·약점 단원을
  JSON 파일에 저장한다. 공개 배포에서는 브라우저 세션별 파일을 사용한다.

정답 원문은 학습 기록에 저장하지 않는다. 채점 순간에만 QuizService가
private 정답 파일을 읽고, LearningMemory에는 결과 통계만 남긴다.
"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from .settings import STRICTNESS_CONFIG


DEFAULT_STATE: dict[str, Any] = {
    "strictness": 2,
    "current_quiz": None,
    "progress": {
        "topic_attempts": {},
        "topic_correct": {},
        "recent_scores": [],
    },
}


def utc_now_iso() -> str:
    """기록 시각을 UTC ISO 문자열로 반환한다."""

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class LearningMemory:
    """진행 중 퀴즈와 누적 학습 통계를 지정된 JSON 파일에 저장한다."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.state: dict[str, Any] = deepcopy(DEFAULT_STATE)

        # 아래 세 값은 '현재 답변 턴'에만 사용하는 임시 산출물이다.
        # app.py가 답변 메시지에 붙인 뒤 다음 턴에서 초기화한다.
        self.last_retrieval: list[dict[str, Any]] = []
        self.last_grade: dict[str, Any] | None = None
        self.last_tool_trace: list[dict[str, str]] = []

        self.load()

    # --------------------------------------------------
    # 파일 입출력
    # --------------------------------------------------

    def load(self) -> None:
        """기존 학습 기록이 있으면 안전하게 읽는다."""

        if not self.path.exists():
            return

        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # 파일이 손상돼도 앱 전체를 중단하지 않고 기본 상태로 시작한다.
            return

        if not isinstance(loaded, dict):
            return

        self.state["strictness"] = int(loaded.get("strictness", 2))
        self.state["current_quiz"] = loaded.get("current_quiz")

        progress = loaded.get("progress", {})
        self.state["progress"] = {
            "topic_attempts": dict(progress.get("topic_attempts", {})),
            "topic_correct": dict(progress.get("topic_correct", {})),
            "recent_scores": list(progress.get("recent_scores", []))[-20:],
        }

    def save(self) -> None:
        """현재 상태를 임시 파일에 쓴 뒤 원본과 교체한다.

        바로 원본에 쓰지 않는 이유는 저장 도중 프로그램이 종료됐을 때
        JSON 파일이 반쯤 기록되는 문제를 줄이기 위해서다.
        """

        self.path.parent.mkdir(parents=True, exist_ok=True)
        safe_state = {
            "strictness": self.strictness,
            "current_quiz": self.state.get("current_quiz"),
            "progress": self.state.get(
                "progress", deepcopy(DEFAULT_STATE["progress"])
            ),
            "updated_at": utc_now_iso(),
        }

        temp_path = self.path.with_suffix(".tmp")
        temp_path.write_text(
            json.dumps(safe_state, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temp_path.replace(self.path)

    # --------------------------------------------------
    # 수업 모드
    # --------------------------------------------------

    @property
    def strictness(self) -> int:
        """내부 수업 모드 번호를 항상 1~4 범위로 반환한다."""

        value = int(self.state.get("strictness", 2))
        return min(4, max(1, value))

    def set_strictness(self, level: int) -> None:
        """수업 모드를 변경하고 즉시 파일에 저장한다."""

        if level not in STRICTNESS_CONFIG:
            raise ValueError("수업 모드는 1~4 중 하나여야 합니다.")
        self.state["strictness"] = level
        self.save()

    # --------------------------------------------------
    # 퀴즈 시작·종료·답안 저장
    # --------------------------------------------------

    @property
    def current_quiz(self) -> dict[str, Any] | None:
        """진행 중 퀴즈가 있으면 dict로, 없으면 None으로 반환한다."""

        quiz = self.state.get("current_quiz")
        return quiz if isinstance(quiz, dict) else None

    def start_quiz(self, questions: list[dict[str, Any]]) -> dict[str, Any]:
        """출제된 문제들을 하나의 퀴즈 세션으로 시작한다."""

        if not questions:
            raise ValueError("출제할 문제가 없습니다.")

        quiz = {
            "session_id": str(uuid4()),
            "question_ids": [question["question_id"] for question in questions],
            "questions": questions,
            "answers": {},
            "hint_counts": {},
            "graded_question_ids": [],
            "started_at": utc_now_iso(),
            "completed_at": None,
        }
        self.state["current_quiz"] = quiz
        self.last_grade = None
        self.save()
        return quiz

    def clear_quiz(self) -> None:
        """현재 퀴즈를 강제로 종료하고 마지막 채점 임시값도 지운다."""

        self.state["current_quiz"] = None
        self.last_grade = None
        self.save()

    def close_completed_quiz(self) -> bool:
        """채점이 끝난 문제 패널만 닫고 마지막 채점 결과는 유지한다."""

        quiz = self.current_quiz
        if not quiz or not quiz.get("completed_at"):
            return False

        self.state["current_quiz"] = None
        self.save()
        return True

    def submit_answers(self, answers_by_number: dict[int, int]) -> dict[str, Any]:
        """문항 번호별 선택값을 question_id 기준으로 저장한다."""

        quiz = self.current_quiz
        if not quiz:
            raise RuntimeError("진행 중인 문제가 없습니다.")

        question_ids = quiz["question_ids"]
        accepted: list[dict[str, int | str]] = []
        rejected: list[int] = []

        for question_no, answer in answers_by_number.items():
            if question_no < 1 or question_no > len(question_ids):
                rejected.append(question_no)
                continue
            if answer not in {1, 2, 3, 4}:
                rejected.append(question_no)
                continue

            question_id = question_ids[question_no - 1]
            quiz["answers"][question_id] = answer
            accepted.append(
                {
                    "question_no": question_no,
                    "question_id": question_id,
                    "answer": answer,
                }
            )

        self.state["current_quiz"] = quiz
        self.save()

        return {
            "accepted": accepted,
            "rejected_question_numbers": rejected,
            "submitted_count": len(quiz["answers"]),
            "total_count": len(question_ids),
            "remaining_count": len(question_ids) - len(quiz["answers"]),
        }

    # --------------------------------------------------
    # 힌트 제한
    # --------------------------------------------------

    def request_hint(self, question_no: int) -> dict[str, Any]:
        """현재 수업 모드의 제한을 적용해 힌트 요청 가능 여부를 반환한다."""

        quiz = self.current_quiz
        if not quiz:
            raise RuntimeError("진행 중인 문제가 없습니다.")
        if question_no < 1 or question_no > len(quiz["question_ids"]):
            raise ValueError("문항 번호가 현재 퀴즈 범위를 벗어났습니다.")

        limit: int | None = STRICTNESS_CONFIG[self.strictness]["hint_limit"]
        question_id = quiz["question_ids"][question_no - 1]
        hint_counts = quiz.setdefault("hint_counts", {})
        used = int(hint_counts.get(question_id, 0))

        if limit is not None and used >= limit:
            return {
                "allowed": False,
                "question_no": question_no,
                "question_id": question_id,
                "used": used,
                "limit": limit,
                "remaining": 0,
                "question": quiz["questions"][question_no - 1],
            }

        used += 1
        hint_counts[question_id] = used
        quiz["hint_counts"] = hint_counts
        self.state["current_quiz"] = quiz
        self.save()

        return {
            "allowed": True,
            "question_no": question_no,
            "question_id": question_id,
            "used": used,
            "limit": limit,
            "remaining": None if limit is None else max(0, limit - used),
            "question": quiz["questions"][question_no - 1],
        }

    # --------------------------------------------------
    # 채점 전 상태 조회
    # --------------------------------------------------

    def current_answers(self) -> dict[str, int]:
        """현재 퀴즈 답안을 question_id: 번호 형식으로 반환한다."""

        quiz = self.current_quiz
        if not quiz:
            return {}
        return {str(key): int(value) for key, value in quiz.get("answers", {}).items()}

    def missing_question_numbers(self) -> list[int]:
        """아직 선택하지 않은 화면상의 문항 번호를 반환한다."""

        quiz = self.current_quiz
        if not quiz:
            return []

        answers = quiz.get("answers", {})
        return [
            number
            for number, question_id in enumerate(quiz["question_ids"], start=1)
            if question_id not in answers
        ]

    # --------------------------------------------------
    # 채점 결과 누적
    # --------------------------------------------------

    def record_grade(self, result: dict[str, Any]) -> int:
        """채점 결과를 통계에 반영하고 새로 집계한 문항 수를 반환한다.

        같은 퀴즈를 여러 번 채점해도 graded_question_ids를 확인하므로
        누적 정답률이 중복 증가하지 않는다.
        """

        quiz = self.current_quiz
        graded_ids: set[str] = set()
        if quiz:
            graded_ids = {
                str(question_id)
                for question_id in quiz.get("graded_question_ids", [])
            }

        new_details = [
            detail
            for detail in result.get("details", [])
            if str(detail.get("question_id", "")) not in graded_ids
        ]

        progress = self.state["progress"]
        attempts = progress["topic_attempts"]
        correct = progress["topic_correct"]

        for detail in new_details:
            topic_id = str(detail.get("topic_id", "UNKNOWN"))
            attempts[topic_id] = int(attempts.get(topic_id, 0)) + 1
            correct[topic_id] = int(correct.get(topic_id, 0)) + int(
                bool(detail.get("correct"))
            )
            graded_ids.add(str(detail.get("question_id", "")))

        if new_details:
            new_correct = sum(int(bool(row.get("correct"))) for row in new_details)
            progress["recent_scores"].append(
                {
                    "at": utc_now_iso(),
                    "correct": new_correct,
                    "total": len(new_details),
                    "accuracy": round(new_correct / len(new_details), 4),
                    "weak_topics": [
                        str(row.get("topic_id", "UNKNOWN"))
                        for row in new_details
                        if not row.get("correct")
                    ][:3],
                }
            )
            progress["recent_scores"] = progress["recent_scores"][-20:]

        if quiz:
            quiz["graded_question_ids"] = sorted(graded_ids)
            quiz["last_graded_at"] = utc_now_iso()

            all_question_ids = set(map(str, quiz.get("question_ids", [])))
            if all_question_ids.issubset(graded_ids):
                quiz["completed_at"] = utc_now_iso()

            self.state["current_quiz"] = quiz

        self.last_grade = result
        self.save()
        return len(new_details)

    def progress_summary(self) -> dict[str, Any]:
        """누적 정답률과 정답률이 낮은 단원을 계산한다."""

        progress = self.state["progress"]
        attempts = progress["topic_attempts"]
        correct = progress["topic_correct"]

        topic_rows: list[dict[str, Any]] = []
        for topic_id, attempt_count in attempts.items():
            attempt_count = int(attempt_count)
            correct_count = int(correct.get(topic_id, 0))
            topic_rows.append(
                {
                    "topic_id": topic_id,
                    "attempts": attempt_count,
                    "correct": correct_count,
                    "accuracy": (
                        round(correct_count / attempt_count, 4)
                        if attempt_count
                        else 0
                    ),
                }
            )

        # 정답률이 낮고 풀이 수가 많은 단원을 우선 약점으로 보여 준다.
        topic_rows.sort(key=lambda row: (row["accuracy"], -row["attempts"]))

        return {
            "recent_scores": progress["recent_scores"][-5:],
            "weak_topics": topic_rows[:5],
            "total_attempts": sum(row["attempts"] for row in topic_rows),
            "total_correct": sum(row["correct"] for row in topic_rows),
        }

    # --------------------------------------------------
    # 한 답변 턴의 부속 결과
    # --------------------------------------------------

    def clear_turn_artifacts(self) -> None:
        """새 질문을 처리하기 전에 이전 턴의 검색·채점·Tool 기록을 지운다."""

        self.last_retrieval = []
        self.last_grade = None
        self.last_tool_trace = []

    def snapshot_turn_artifacts(self) -> dict[str, Any]:
        """현재 턴의 부속 결과를 대화 메시지에 붙일 수 있도록 복사한다."""

        return {
            "retrieval": deepcopy(self.last_retrieval),
            "grade": deepcopy(self.last_grade),
            "tool_trace": deepcopy(self.last_tool_trace),
        }
