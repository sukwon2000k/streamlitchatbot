"""데이터 경계, RAG 폴백, 문제 출제, 채점, Memory의 핵심 단위 테스트."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.curriculum_service import CurriculumService
from src.memory_service import LearningMemory
from src.offline_router import OfflineRouter
from src.quiz_service import QuizService
from src.rag_service import RAGService
from src.settings import STRICTNESS_CONFIG, Settings


class PrototypeCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.settings = Settings()
        cls.curriculum = CurriculumService(cls.settings.curriculum_path)
        cls.quiz = QuizService(
            cls.settings.public_quiz_path,
            cls.settings.private_answer_path,
        )
        cls.rag = RAGService(
            data_path=cls.settings.rag_path,
            vector_db_dir=cls.settings.vector_db_dir,
            collection_name=cls.settings.collection_name,
            embedding_model=cls.settings.embedding_model,
            api_key="",
        )

    def test_corpus_counts(self) -> None:
        self.assertEqual(self.rag.record_count, 396)
        self.assertGreaterEqual(self.quiz.question_count, 150)
        self.assertEqual(self.curriculum.exam_summary()["topic_count"], 30)

    def test_numeric_stages_are_configured(self) -> None:
        self.assertEqual("1단계 · 친절한 학습", STRICTNESS_CONFIG[1]["title"])
        self.assertEqual("2단계 · 기본 학습", STRICTNESS_CONFIG[2]["title"])
        self.assertEqual("3단계 · 집중 훈련", STRICTNESS_CONFIG[3]["title"])
        self.assertEqual("4단계 · 실전 시험", STRICTNESS_CONFIG[4]["title"])
        self.assertIsNone(STRICTNESS_CONFIG[1]["hint_limit"])
        self.assertEqual(STRICTNESS_CONFIG[4]["hint_limit"], 0)

    def test_public_questions_do_not_contain_answers(self) -> None:
        forbidden = {"answer_index", "answer_text", "explanation"}
        for row in self.quiz.public_questions:
            self.assertFalse(forbidden.intersection(row))

    def test_local_retrieval(self) -> None:
        results = self.rag.search("윈도우 함수 RANK DENSE_RANK", k=4)
        self.assertTrue(results)
        joined = " ".join(str(row.get("text", "")) for row in results)
        self.assertIn("RANK", joined.upper())

    def test_quiz_memory_and_grade(self) -> None:
        selected = self.quiz.select_questions(count=3, topic_query="정규화", seed=3)
        with tempfile.TemporaryDirectory() as temp_dir:
            memory = LearningMemory(Path(temp_dir) / "progress.json")
            memory.start_quiz(selected)
            memory.submit_answers({1: 1, 2: 2, 3: 3})
            self.assertEqual(memory.missing_question_numbers(), [])

            grade = self.quiz.grade(memory.current_answers())
            first_recorded = memory.record_grade(grade)
            second_recorded = memory.record_grade(grade)

            self.assertEqual(first_recorded, 3)
            self.assertEqual(second_recorded, 0)
            self.assertEqual(memory.progress_summary()["total_attempts"], 3)

    def test_completed_quiz_can_close_without_losing_grade(self) -> None:
        selected = self.quiz.select_questions(count=2, topic_query="정규화", seed=23)
        with tempfile.TemporaryDirectory() as temp_dir:
            memory = LearningMemory(Path(temp_dir) / "progress.json")
            memory.start_quiz(selected)
            memory.submit_answers({1: 1, 2: 2})
            grade = self.quiz.grade(memory.current_answers())
            memory.record_grade(grade)

            self.assertTrue(memory.close_completed_quiz())
            self.assertIsNone(memory.current_quiz)
            self.assertEqual(memory.last_grade, grade)

    def test_chat_numeric_answer_is_not_saved(self) -> None:
        selected = self.quiz.select_questions(count=2, topic_query="정규화", seed=17)
        with tempfile.TemporaryDirectory() as temp_dir:
            memory = LearningMemory(Path(temp_dir) / "progress.json")
            router = OfflineRouter(
                curriculum=self.curriculum,
                rag=self.rag,
                quiz=self.quiz,
                memory=memory,
            )
            memory.start_quiz(selected)
            response = router.handle("1번 2, 2번 4")

            self.assertIn("문제 카드", response)
            self.assertEqual(memory.current_answers(), {})

    def test_all_modes_block_incomplete_grading(self) -> None:
        selected = self.quiz.select_questions(count=2, topic_query="정규화", seed=19)

        for level in (1, 2, 3, 4):
            with self.subTest(level=level), tempfile.TemporaryDirectory() as temp_dir:
                memory = LearningMemory(Path(temp_dir) / "progress.json")
                memory.set_strictness(level)
                memory.start_quiz(selected)
                memory.submit_answers({1: 2})

                router = OfflineRouter(
                    curriculum=self.curriculum,
                    rag=self.rag,
                    quiz=self.quiz,
                    memory=memory,
                )
                response = router.handle("채점해줘")

                self.assertIn("선택하지 않은 문제", response)
                self.assertIsNone(memory.current_quiz.get("completed_at"))

    def test_hint_limits_follow_stage(self) -> None:
        selected = self.quiz.select_questions(count=1, topic_query="정규화", seed=5)

        with tempfile.TemporaryDirectory() as temp_dir:
            memory = LearningMemory(Path(temp_dir) / "progress.json")
            memory.start_quiz(selected)

            memory.set_strictness(1)
            for _ in range(5):
                self.assertTrue(memory.request_hint(1)["allowed"])

            memory.set_strictness(3)
            # 이미 사용한 횟수가 있으므로 새 세션에서 1회 제한을 확인한다.
            memory.start_quiz(selected)
            self.assertTrue(memory.request_hint(1)["allowed"])
            self.assertFalse(memory.request_hint(1)["allowed"])

            memory.set_strictness(4)
            memory.start_quiz(selected)
            self.assertFalse(memory.request_hint(1)["allowed"])


if __name__ == "__main__":
    unittest.main()
