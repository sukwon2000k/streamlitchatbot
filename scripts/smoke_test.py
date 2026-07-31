"""API와 Streamlit 없이 데이터·검색·출제·채점 흐름을 빠르게 검증한다.

실행:
    python scripts/smoke_test.py
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.curriculum_service import CurriculumService  # noqa: E402
from src.memory_service import LearningMemory  # noqa: E402
from src.offline_router import OfflineRouter  # noqa: E402
from src.quiz_service import QuizService  # noqa: E402
from src.rag_service import RAGService  # noqa: E402
from src.settings import Settings  # noqa: E402


def main() -> None:
    """핵심 기능을 순서대로 실행하고 하나라도 실패하면 AssertionError를 낸다."""

    settings = Settings()
    curriculum = CurriculumService(settings.curriculum_path)
    rag = RAGService(
        data_path=settings.rag_path,
        vector_db_dir=settings.vector_db_dir,
        collection_name=settings.collection_name,
        embedding_model=settings.embedding_model,
        api_key="",  # 외부 API 없이 키워드 검색만 검증한다.
    )
    quiz = QuizService(settings.public_quiz_path, settings.private_answer_path)

    # 1. 데이터 개수와 공개·비공개 경계 확인
    assert rag.record_count == 396, rag.record_count
    assert quiz.question_count >= 150, quiz.question_count
    assert curriculum.exam_summary()["topic_count"] == 30

    forbidden = {"answer_index", "answer_text", "explanation"}
    for row in quiz.public_questions:
        assert not forbidden.intersection(row), row["question_id"]

    # 2. 로컬 RAG 검색 확인
    retrieval = rag.search("제2정규형 부분 함수 종속", k=4)
    assert retrieval
    assert any("정규" in str(row.get("text", "")) for row in retrieval)

    # 3. 문제 출제 → 일부 답안 → 채점 차단 → 전체 답안 → 채점
    with tempfile.TemporaryDirectory() as temp_dir:
        memory = LearningMemory(Path(temp_dir) / "progress.json")
        router = OfflineRouter(
            curriculum=curriculum,
            rag=rag,
            quiz=quiz,
            memory=memory,
        )

        response = router.handle("정규화 문제 3개 내줘")
        assert "현재 문제" in response
        assert memory.current_quiz and len(memory.current_quiz["question_ids"]) == 3

        memory.submit_answers({1: 1})
        assert "선택하지 않은" in router.handle("채점해줘")

        # 숫자 답안을 채팅에 입력해도 자동 저장하지 않는다.
        assert "현재 문제" in router.handle("2번 1, 3번 1")

        memory.submit_answers({2: 1, 3: 1})
        assert memory.missing_question_numbers() == []
        assert "채점 결과" in router.handle("채점해줘")
        assert memory.progress_summary()["total_attempts"] == 3

    report = {
        "pass": True,
        "rag_records": rag.record_count,
        "questions_public": quiz.question_count,
        "questions_private": len(quiz.private_answers),
        "curriculum_topics": curriculum.exam_summary()["topic_count"],
        "local_retrieval_top": [row["record_id"] for row in retrieval],
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
