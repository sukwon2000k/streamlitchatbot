"""SQLD 문제 출제와 채점을 담당하는 모듈.

문제 데이터는 의도적으로 두 파일로 분리한다.
- public JSONL: 문제·선택지만 포함하며 화면 출제에 사용
- private JSONL: 정답·해설을 포함하며 서버 채점에만 사용

이 분리를 통해 문제를 보여 주는 시점에 정답이 LLM 문맥이나 브라우저로
노출되는 위험을 줄인다.
"""

from __future__ import annotations

import json
import random
import re
from collections import Counter
from pathlib import Path
from typing import Any


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    """JSONL을 읽고 오류가 난 행 번호를 포함해 예외를 발생시킨다."""

    rows: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8") as file:
        for line_no, raw_line in enumerate(file, start=1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"JSONL 오류: {path} {line_no}행") from exc
    return rows


class QuizService:
    """문제 필터링·무작위 추출·정답 채점을 한곳에서 처리한다."""

    def __init__(self, public_path: Path, private_path: Path) -> None:
        self.public_path = Path(public_path)
        self.private_path = Path(private_path)

        self.public_questions = load_jsonl(self.public_path)
        self.private_answers = {
            row["question_id"]: row for row in load_jsonl(self.private_path)
        }
        self._validate_alignment()

    def _validate_alignment(self) -> None:
        """모든 공개 문제에 대응하는 비공개 정답이 있는지 확인한다."""

        public_ids = {question["question_id"] for question in self.public_questions}
        private_ids = set(self.private_answers)
        missing = public_ids - private_ids

        if missing:
            sample = ", ".join(sorted(missing)[:5])
            raise ValueError(f"비공개 정답이 없는 문제: {sample}")

    @property
    def question_count(self) -> int:
        """공개 문제은행의 전체 문항 수를 반환한다."""

        return len(self.public_questions)

    # --------------------------------------------------
    # 단원 검색과 문제 필터링
    # --------------------------------------------------

    def available_topics(self) -> list[dict[str, str]]:
        """문제은행에 실제 존재하는 단원 목록을 중복 없이 반환한다."""

        seen: dict[str, dict[str, str]] = {}
        for row in self.public_questions:
            topic_id = str(row.get("topic_id", ""))
            if topic_id and topic_id not in seen:
                seen[topic_id] = {
                    "topic_id": topic_id,
                    "topic": str(row.get("topic", topic_id)),
                    "subject_id": str(row.get("subject_id", "")),
                    "subject": str(row.get("subject", "")),
                }
        return sorted(seen.values(), key=lambda item: (item["subject_id"], item["topic_id"]))

    def resolve_topic_id(self, query: str | None) -> str | None:
        """사용자의 단원명 또는 topic_id를 문제은행의 topic_id로 변환한다."""

        if not query:
            return None

        normalized = re.sub(r"\s+", "", query).lower()
        if not normalized:
            return None

        topics = self.available_topics()

        # 1. topic_id를 직접 입력한 경우
        for row in topics:
            if normalized == row["topic_id"].lower():
                return row["topic_id"]

        # 2. 단원명이 서로 포함되는 경우
        candidates: list[dict[str, str]] = []
        for row in topics:
            topic_norm = re.sub(r"\s+", "", row["topic"]).lower()
            if topic_norm in normalized or normalized in topic_norm:
                candidates.append(row)

        if candidates:
            candidates.sort(key=lambda item: len(item["topic"]), reverse=True)
            return candidates[0]["topic_id"]

        # 3. 문제의 keywords와 질문 단어가 겹치는 경우
        scores: Counter[str] = Counter()
        query_tokens = set(re.findall(r"[가-힣A-Za-z0-9_]+", query.lower()))
        for row in self.public_questions:
            tokens = set(str(value).lower() for value in row.get("keywords", []))
            overlap = len(query_tokens & tokens)
            if overlap:
                scores[str(row.get("topic_id", ""))] += overlap

        return scores.most_common(1)[0][0] if scores else None

    def select_questions(
        self,
        *,
        count: int = 5,
        subject_id: str | None = None,
        topic_query: str | None = None,
        difficulty: str | None = None,
        mock_set: str | None = None,
        seed: int | None = None,
    ) -> list[dict[str, Any]]:
        """조건에 맞는 문제를 필터링한 뒤 무작위로 선택한다."""

        if count < 1 or count > 50:
            raise ValueError("문항 수는 1~50개로 지정하세요.")

        rows = list(self.public_questions)
        normalized_subject = (subject_id or "").strip().upper()
        normalized_difficulty = (difficulty or "").strip()
        normalized_mock = (mock_set or "").strip().upper()
        topic_id = self.resolve_topic_id(topic_query)

        if normalized_subject:
            if normalized_subject in {"1", "1과목", "S1"}:
                normalized_subject = "S1"
            elif normalized_subject in {"2", "2과목", "S2"}:
                normalized_subject = "S2"
            rows = [
                question
                for question in rows
                if question.get("subject_id") == normalized_subject
            ]

        if topic_query and not topic_id:
            raise ValueError(f"'{topic_query}'에 해당하는 단원을 찾지 못했습니다.")
        if topic_id:
            rows = [question for question in rows if question.get("topic_id") == topic_id]

        if normalized_difficulty:
            if normalized_difficulty not in {"상", "중", "하"}:
                raise ValueError("난이도는 상·중·하 중 하나로 지정하세요.")
            rows = [
                question
                for question in rows
                if question.get("difficulty") == normalized_difficulty
            ]

        if normalized_mock:
            normalized_mock = normalized_mock.replace("SET-", "")
            if normalized_mock not in {"A", "B", "C"}:
                raise ValueError("현재 모의고사 세트는 A·B·C를 지원합니다.")
            rows = [
                question
                for question in rows
                if str(question.get("mock_set", "")).upper() == normalized_mock
            ]

        if not rows:
            raise ValueError("조건에 맞는 문제가 없습니다.")
        if count > len(rows):
            raise ValueError(
                f"조건에 맞는 문제는 {len(rows)}개입니다. 문항 수를 줄여 주세요."
            )

        rng = random.Random(seed)
        if normalized_mock and count == len(rows):
            selected = sorted(rows, key=lambda row: int(row.get("mock_question_no", 0)))
        else:
            selected = rng.sample(rows, count)
            if normalized_mock:
                selected.sort(key=lambda row: int(row.get("mock_question_no", 0)))

        # 원본 객체를 직접 수정하지 않도록 새 dict로 복사한다.
        return [dict(row) for row in selected]

    # --------------------------------------------------
    # 화면 안내와 이전 버전 호환
    # --------------------------------------------------

    @staticmethod
    def format_questions(questions: list[dict[str, Any]]) -> str:
        """문제 본문 대신 출제 완료 안내만 채팅 메시지로 만든다.

        실제 문제와 선택지는 app.py 아래의 라디오 카드에서 한 번만 표시한다.
        """

        if not questions:
            return "출제된 문제가 없습니다."

        topics: list[str] = []
        difficulties: list[str] = []

        for question in questions:
            topic = str(question.get("topic", "SQLD"))
            difficulty = str(question.get("difficulty", "-"))
            if topic not in topics:
                topics.append(topic)
            if difficulty not in difficulties:
                difficulties.append(difficulty)

        topic_text = ", ".join(topics[:4])
        if len(topics) > 4:
            topic_text += f" 외 {len(topics) - 4}개 단원"

        return (
            f"## {len(questions)}문항을 준비했어\n\n"
            f"- 범위: {topic_text}\n"
            f"- 난이도: {'·'.join(difficulties)}\n\n"
            "아래 **현재 문제** 카드에서 각 문항의 답 번호를 선택해. "
            "선택은 채점 전까지 자유롭게 바꿀 수 있고 자동 저장돼.\n\n"
            "모두 선택한 뒤 채팅창에 **채점해줘**라고 입력하면 돼."
        )

    @staticmethod
    def parse_answers(text: str, question_count: int) -> dict[int, int]:
        """채팅으로 숫자 답안을 입력하려는 시도를 감지한다.

        현재 버전은 라디오 선택을 사용하므로 실제 저장에는 쓰지 않는다.
        다만 사용자가 '1번 2, 2번 4'처럼 입력했을 때 올바른 UI를 안내하기
        위해 이 함수로 답안 형태인지 판별한다.
        """

        if not text.strip():
            return {}

        pair_patterns = [
            r"(\d+)\s*번\s*(?:은|는|:|=|-)?\s*([1-4])\s*번?",
            r"(\d+)\s*[:=]\s*([1-4])",
        ]

        parsed: dict[int, int] = {}
        for pattern in pair_patterns:
            for question_no, answer in re.findall(pattern, text):
                parsed[int(question_no)] = int(answer)
        if parsed:
            return parsed

        # '2번 힌트'를 답안으로 오인하지 않도록 숫자 외 잔여 문자를 검사한다.
        residue = re.sub(r"답안|정답|답|번|은|는", "", text)
        residue = re.sub(r"[1-4\s,:=/|.\-]", "", residue)
        if residue:
            return {}

        numbers = [int(value) for value in re.findall(r"(?<!\d)[1-4](?!\d)", text)]
        if 1 <= len(numbers) <= question_count:
            return {
                index: answer
                for index, answer in enumerate(numbers, start=1)
            }
        return {}

    # --------------------------------------------------
    # 비공개 정답 기반 채점
    # --------------------------------------------------

    def grade(self, answers: dict[str, int]) -> dict[str, Any]:
        """question_id별 답안을 비공개 정답과 비교해 상세 결과를 만든다."""

        if not answers:
            raise ValueError("제출된 답안이 없습니다.")

        details: list[dict[str, Any]] = []
        subject_correct: Counter[str] = Counter()
        subject_total: Counter[str] = Counter()
        topic_wrong: Counter[str] = Counter()

        for question_id, raw_answer in answers.items():
            if question_id not in self.private_answers:
                raise KeyError(f"알 수 없는 question_id: {question_id}")
            if raw_answer not in {1, 2, 3, 4}:
                raise ValueError(f"{question_id} 답안은 1~4여야 합니다.")

            question = self.private_answers[question_id]
            correct = raw_answer == int(question["answer_index"])
            subject_id = str(question.get("subject_id", ""))
            topic_id = str(question.get("topic_id", ""))

            subject_total[subject_id] += 1
            subject_correct[subject_id] += int(correct)
            if not correct:
                topic_wrong[topic_id] += 1

            details.append(
                {
                    "question_id": question_id,
                    "question": question.get("question", ""),
                    "choices": question.get("choices", []),
                    "submitted_answer": raw_answer,
                    "answer_index": int(question["answer_index"]),
                    "answer_text": question.get("answer_text", ""),
                    "correct": correct,
                    "subject_id": subject_id,
                    "subject": question.get("subject", ""),
                    "topic_id": topic_id,
                    "topic": question.get("topic", ""),
                    "explanation": question.get("explanation", ""),
                    "knowledge_refs": question.get("knowledge_refs", []),
                }
            )

        correct_count = sum(int(row["correct"]) for row in details)
        total_count = len(details)

        result: dict[str, Any] = {
            "correct_count": correct_count,
            "total_count": total_count,
            "accuracy": round(correct_count / total_count, 4),
            "score_per_2_points": correct_count * 2,
            "subject_summary": {
                subject_id: {
                    "correct": subject_correct[subject_id],
                    "total": subject_total[subject_id],
                    "accuracy": round(
                        subject_correct[subject_id] / subject_total[subject_id], 4
                    ),
                }
                for subject_id in sorted(subject_total)
            },
            "weak_topics": [topic for topic, _ in topic_wrong.most_common(3)],
            "details": details,
        }

        # 정확히 50문항(1과목 10, 2과목 40)일 때만 실제 시험형 판정을 붙인다.
        if total_count == 50 and subject_total["S1"] == 10 and subject_total["S2"] == 40:
            score = correct_count * 2
            subject_1_pass = subject_correct["S1"] >= 4
            subject_2_pass = subject_correct["S2"] >= 16
            result["official_scale"] = {
                "score": score,
                "s1_cutoff_pass": subject_1_pass,
                "s2_cutoff_pass": subject_2_pass,
                "passed": score >= 60 and subject_1_pass and subject_2_pass,
            }

        return result

    @staticmethod
    def compact_grade_markdown(result: dict[str, Any]) -> str:
        """채팅 본문에 표시할 짧은 채점 요약을 만든다."""

        correct = result["correct_count"]
        total = result["total_count"]
        accuracy = result["accuracy"] * 100
        lines = [
            "## 채점 결과",
            f"- 정답: **{correct}/{total}**",
            f"- 정답률: **{accuracy:.1f}%**",
        ]

        official = result.get("official_scale")
        if official:
            lines.extend(
                [
                    f"- 환산 점수: **{official['score']}점**",
                    f"- 합격 판정: **{'합격' if official['passed'] else '불합격'}**",
                ]
            )

        wrong = [row for row in result["details"] if not row["correct"]]
        if wrong:
            lines.append("\n### 오답 요약")
            for row in wrong[:10]:
                lines.append(
                    f"- {row['topic']} · 제출 {row['submitted_answer']}번 / "
                    f"정답 {row['answer_index']}번"
                )
            if len(wrong) > 10:
                lines.append(
                    f"- 나머지 오답 {len(wrong) - 10}개는 상세 채점표에서 확인하세요."
                )
        else:
            lines.append("\n모든 문항을 맞혔습니다.")

        lines.append("\n문항별 해설은 답변 아래의 **상세 채점표**에서 확인할 수 있습니다.")
        return "\n".join(lines)
