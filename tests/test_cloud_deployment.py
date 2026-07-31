"""Streamlit Cloud 배포 설정과 다중 사용자 분리를 검증한다."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.rag_service import RAGService
from src.settings import Settings


class CloudDeploymentTests(unittest.TestCase):
    def test_settings_read_environment_without_exposing_key(self) -> None:
        with patch.dict(
            os.environ,
            {
                "OPENAI_API_KEY": "test-secret-value",
                "APP_DEPLOYMENT_MODE": "streamlit_cloud",
                "MULTI_USER_MODE": "true",
                "MAX_LLM_CALLS_PER_SESSION": "7",
            },
            clear=False,
        ):
            settings = Settings()
            self.assertTrue(settings.llm_enabled)
            self.assertTrue(settings.is_streamlit_cloud)
            self.assertTrue(settings.multi_user_mode)
            self.assertEqual(settings.max_llm_calls_per_session, 7)

    def test_multi_user_progress_paths_are_isolated(self) -> None:
        with patch.dict(os.environ, {"MULTI_USER_MODE": "true"}, clear=False):
            settings = Settings()
            first = settings.progress_path_for("session-A")
            second = settings.progress_path_for("session-B")
            self.assertNotEqual(first, second)
            self.assertIn("session-A", first.name)
            self.assertIn("session-B", second.name)

    def test_llm_session_limit(self) -> None:
        with patch.dict(
            os.environ,
            {"MAX_LLM_CALLS_PER_SESSION": "3"},
            clear=False,
        ):
            settings = Settings()
            self.assertEqual(settings.llm_calls_remaining(0), 3)
            self.assertEqual(settings.llm_calls_remaining(2), 1)
            self.assertEqual(settings.llm_calls_remaining(3), 0)

    def test_rag_index_requires_completion_marker(self) -> None:
        settings = Settings()
        with tempfile.TemporaryDirectory() as temp_dir:
            vector_dir = Path(temp_dir) / "chroma"
            vector_dir.mkdir()
            (vector_dir / "partial.tmp").write_text("partial", encoding="utf-8")
            service = RAGService(
                data_path=settings.rag_path,
                vector_db_dir=vector_dir,
                collection_name=settings.collection_name,
                embedding_model=settings.embedding_model,
                api_key="",
            )
            self.assertFalse(service.vector_index_ready())


if __name__ == "__main__":
    unittest.main()
