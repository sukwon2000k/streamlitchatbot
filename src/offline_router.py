"""OpenAI API 없이도 핵심 기능을 시연하는 규칙 기반 요청 라우터.

이 모드는 LLM Agent를 대체하는 최종 기능이 아니라 다음 목적의 안전망이다.
- API 키를 넣기 전 UI와 문제·채점 흐름 확인
- 발표 중 API 장애가 발생해도 프로토타입 시연 지속
- RAG JSONL과 Tool 로직 자체의 독립 테스트

요청 분류는 if/elif 키워드 규칙으로 처리한다.
"""

from __future__ import annotations

import re

from .curriculum_service import CurriculumService
from .memory_service import LearningMemory
from .quiz_service import QuizService
from .rag_service import RAGService
from .settings import STRICTNESS_CONFIG


class OfflineRouter:
    """사용자 문장을 목차·검색·문제·힌트·채점·통계 기능으로 연결한다."""

    def __init__(
        self,
        *,
        curriculum: CurriculumService,
        rag: RAGService,
        quiz: QuizService,
        memory: LearningMemory,
        public_mode: bool = False,
    ) -> None:
        self.curriculum = curriculum
        self.rag = rag
        self.quiz = quiz
        self.memory = memory
        self.public_mode = public_mode

    # --------------------------------------------------
    # 사용자 문장에서 문제 조건 추출
    # --------------------------------------------------

    @staticmethod
    def _extract_count(text: str, default: int = 5) -> int:
        """'5개', '10문항' 같은 문항 수를 추출하고 1~50으로 제한한다."""

        match = re.search(r"(\d+)\s*(?:개|문제|문항)", text)
        if not match:
            return default
        return min(max(int(match.group(1)), 1), 50)

    @staticmethod
    def _extract_mock_set(text: str) -> str | None:
        """'모의고사 A' 또는 '세트 B'에서 A·B·C를 추출한다."""

        match = re.search(r"(?:모의고사|세트)\s*([ABCabc])", text)
        return match.group(1).upper() if match else None

    @staticmethod
    def _extract_difficulty(text: str) -> str | None:
        """상·중·하 난이도 표현을 표준값으로 변환한다."""

        if re.search(r"(?:난이도\s*)?상(?:급|난이도)?", text):
            return "상"
        if re.search(r"(?:난이도\s*)?중(?:급|난이도)?", text):
            return "중"
        if re.search(r"(?:난이도\s*)?하(?:급|난이도)?", text):
            return "하"
        return None

    def _find_topic_query(self, text: str) -> str | None:
        """문장 안에서 문제은행에 존재하는 단원명을 찾는다."""

        normalized = re.sub(r"\s+", "", text).lower()
        candidates = self.quiz.available_topics()
        candidates.sort(key=lambda row: len(row["topic"]), reverse=True)

        for row in candidates:
            topic_norm = re.sub(r"\s+", "", row["topic"]).lower()
            if topic_norm and topic_norm in normalized:
                return row["topic"]
        return None

    # --------------------------------------------------
    # Tool에 해당하는 실제 기능
    # --------------------------------------------------

    def _start_quiz(self, text: str) -> tuple[str, list[dict[str, str]]]:
        """문항 수·단원·난이도·세트를 추출해 QuizService로 출제한다."""

        count = self._extract_count(text, default=5)
        mock_set = self._extract_mock_set(text)
        difficulty = self._extract_difficulty(text)
        topic_query = self._find_topic_query(text)

        if "모의고사" in text and ("전체" in text or "실전" in text) and mock_set:
            count = 50
        elif "모의고사" in text and not re.search(r"\d+\s*(?:개|문항)", text):
            count = 10

        selected = self.quiz.select_questions(
            count=count,
            topic_query=topic_query,
            difficulty=difficulty,
            mock_set=mock_set,
        )
        self.memory.start_quiz(selected)

        trace = [
            {
                "tool": "select_questions",
                "input": (
                    f"count={count}, topic={topic_query}, "
                    f"difficulty={difficulty}, mock_set={mock_set}"
                ),
                "output": f"{len(selected)}문항 출제",
            }
        ]
        return self.quiz.format_questions(selected), trace

    def _hint(self, text: str) -> tuple[str, list[dict[str, str]]]:
        """수업 모드별 횟수 제한을 확인한 뒤 RAG 자료에서 힌트를 만든다."""

        if not self.memory.current_quiz:
            return "진행 중인 문제가 없습니다. 먼저 문제를 요청하세요.", []

        match = re.search(r"(\d+)\s*번", text)
        question_no = int(match.group(1)) if match else 1
        request = self.memory.request_hint(question_no)

        if not request["allowed"]:
            mode_title = STRICTNESS_CONFIG[self.memory.strictness]["title"]
            if request["limit"] == 0:
                message = f"현재 {mode_title}에서는 힌트를 제공하지 않습니다."
            else:
                message = (
                    f"{question_no}번 문제의 힌트 한도 "
                    f"{request['limit']}회를 모두 사용했습니다."
                )
            return message, [
                {
                    "tool": "get_quiz_hint",
                    "input": f"question_no={question_no}",
                    "output": "힌트 제한으로 거부",
                }
            ]

        question = request["question"]
        topic = str(question.get("topic", "SQLD 핵심 개념"))
        results = self.rag.search(f"{topic} 핵심 개념", k=3)
        self.memory.last_retrieval = results

        source_text = str(results[0].get("text", "")) if results else topic
        max_length = {1: 360, 2: 240, 3: 130}.get(self.memory.strictness, 100)
        hint_text = source_text[:max_length].rstrip()
        if len(source_text) > max_length:
            hint_text += "…"

        remaining = request["remaining"]
        remaining_text = "제한 없음" if remaining is None else f"남은 힌트 {remaining}회"
        message = (
            f"### {question_no}번 힌트\n"
            "정답 선택지를 직접 말하지 않고 관련 개념만 짚겠습니다.\n\n"
            f"{hint_text}\n\n"
            f"{remaining_text}"
        )
        return message, [
            {
                "tool": "get_quiz_hint",
                "input": f"question_no={question_no}",
                "output": f"힌트 {request['used']}회차 제공",
            }
        ]

    def _grade(self) -> tuple[str, list[dict[str, str]]]:
        """모든 라디오 답이 선택됐는지 확인한 뒤 비공개 정답으로 채점한다."""

        if not self.memory.current_quiz:
            return "채점할 문제가 없습니다. 먼저 문제를 풀어 주세요.", []

        missing = self.memory.missing_question_numbers()
        if missing:
            sample = ", ".join(str(number) for number in missing[:15])
            suffix = "…" if len(missing) > 15 else ""
            return (
                f"아직 선택하지 않은 문제가 있습니다: {sample}{suffix}\n\n"
                "문제 카드에서 모든 답을 선택한 뒤 다시 `채점해줘`라고 입력하세요.",
                [
                    {
                        "tool": "grade_quiz",
                        "input": "current_quiz",
                        "output": f"미응답 {len(missing)}개로 채점 보류",
                    }
                ],
            )

        answers = self.memory.current_answers()
        if not answers:
            return (
                "아직 선택한 답안이 없습니다. 문제 카드의 번호를 먼저 선택하세요.",
                [
                    {
                        "tool": "grade_quiz",
                        "input": "current_quiz",
                        "output": "제출 답안 없음",
                    }
                ],
            )

        result = self.quiz.grade(answers)
        self.memory.record_grade(result)
        return (
            self.quiz.compact_grade_markdown(result),
            [
                {
                    "tool": "grade_quiz",
                    "input": f"답안 {len(answers)}개",
                    "output": (
                        f"{result['correct_count']}/{result['total_count']} 정답"
                    ),
                }
            ],
        )

    def _progress(self) -> tuple[str, list[dict[str, str]]]:
        """누적 풀이·정답률·약점 단원을 화면용 Markdown으로 만든다."""

        summary = self.memory.progress_summary()
        if summary["total_attempts"] == 0:
            text = "아직 저장된 학습 기록이 없습니다. 문제를 풀고 채점하면 기록됩니다."
        else:
            accuracy = summary["total_correct"] / summary["total_attempts"] * 100
            lines = [
                "## 학습 현황",
                f"- 누적 풀이: {summary['total_attempts']}문항",
                f"- 누적 정답률: {accuracy:.1f}%",
            ]

            if summary["weak_topics"]:
                lines.append("\n### 우선 복습 단원")
                for row in summary["weak_topics"][:3]:
                    lines.append(
                        f"- {row['topic_id']}: {row['correct']}/{row['attempts']} 정답 "
                        f"({row['accuracy'] * 100:.1f}%)"
                    )
            text = "\n".join(lines)

        return text, [
            {
                "tool": "get_learning_progress",
                "input": "",
                "output": "학습 통계 조회",
            }
        ]

    def _explain(self, text: str) -> tuple[str, list[dict[str, str]]]:
        """키워드 또는 Chroma 검색 결과를 API 없는 화면용 설명으로 압축한다."""

        results = self.rag.search(text, k=4)
        self.memory.last_retrieval = results

        if self.public_mode:
            lines = [
                "## 관련 학습자료 정리",
                "질문과 관련된 SQLD 학습자료의 핵심 내용을 정리했어.",
                "",
            ]
        else:
            lines = [
                "## 검색 자료 기반 설명",
                "현재는 API 키가 없는 데모 모드라서 검색된 자료를 압축해 보여줍니다.",
                "",
            ]
        for result in results[:3]:
            lines.extend(
                [
                    f"### {result.get('topic') or result.get('section_path')}",
                    str(result.get("text", "")),
                    "",
                ]
            )

        if not self.public_mode:
            lines.append(
                "OpenAI API와 Chroma를 연결하면 Agent가 이 자료를 바탕으로 "
                "질문에 맞게 다시 구성합니다."
            )
        trace = [
            {
                "tool": "search_sqld_knowledge",
                "input": text,
                "output": f"{len(results)}개 문서 검색 · {self.rag.mode_label()}",
            }
        ]
        return "\n".join(lines), trace

    # --------------------------------------------------
    # 요청 분류 순서
    # --------------------------------------------------

    def handle(self, text: str) -> str:
        """입력 문장을 우선순위에 따라 적절한 로컬 기능으로 보낸다."""

        normalized = text.strip()
        lowered = normalized.lower()
        self.memory.clear_turn_artifacts()

        try:
            # 1. 목차와 시험 구조
            if any(
                keyword in normalized
                for keyword in ["목차", "과목", "시험 구조", "출제 범위"]
            ):
                response = self.curriculum.format_outline()
                trace = [
                    {
                        "tool": "get_sqld_curriculum",
                        "input": normalized,
                        "output": "SQLD 목차 반환",
                    }
                ]

            # 2. 누적 학습 기록
            elif any(
                keyword in normalized
                for keyword in ["학습 현황", "최근 점수", "약점", "정답률"]
            ):
                response, trace = self._progress()

            # 3. 채점은 문제 요청보다 먼저 판별해야 한다.
            elif any(
                keyword in normalized
                for keyword in ["채점", "점수 내", "정답 확인"]
            ):
                response, trace = self._grade()

            # 4. 힌트
            elif "힌트" in normalized:
                response, trace = self._hint(normalized)

            # 5. 채팅 숫자 답안은 저장하지 않고 라디오 UI로 안내한다.
            elif self.memory.current_quiz and self.quiz.parse_answers(
                normalized, len(self.memory.current_quiz["question_ids"])
            ):
                response = (
                    "답안 번호는 채팅으로 입력하지 않아도 됩니다. "
                    "현재 문제 카드에서 보기 번호를 선택하세요. "
                    "선택은 즉시 저장되고 채점 전까지 변경할 수 있습니다."
                )
                trace = [
                    {
                        "tool": "quiz_answer_ui",
                        "input": normalized,
                        "output": "채팅 숫자 답안을 저장하지 않고 라디오 UI 안내",
                    }
                ]

            # 6. 문제·모의고사 요청
            elif any(keyword in normalized for keyword in ["문제", "모의고사", "퀴즈"]):
                response, trace = self._start_quiz(normalized)

            # 7. 간단한 인사
            elif lowered in {"안녕", "안녕하세요", "시작", "공부 시작"}:
                response = (
                    "무엇을 알려줄까?\n\n"
                    "예: `전체 목차`, `정규화 설명`, `조인 문제 5개`, "
                    "`모의고사 A 10문항`, `학습 현황`"
                )
                trace = []

            # 8. 나머지는 개념 검색으로 처리한다.
            else:
                response, trace = self._explain(normalized)

        except (ValueError, RuntimeError, KeyError) as exc:
            response = (
                "요청을 처리하지 못했어. 문장을 조금 더 간단하게 바꿔서 다시 입력해줘."
                if self.public_mode
                else f"요청을 처리하지 못했습니다: {exc}"
            )
            trace = [
                {
                    "tool": "offline_router",
                    "input": normalized,
                    "output": str(exc),
                }
            ]

        self.memory.last_tool_trace = trace
        return response
