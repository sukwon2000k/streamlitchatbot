"""지인 공개 화면에서 내부 구현 정보가 숨겨지는지 검증한다."""

from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from src.agent_service import build_system_prompt
from src.settings import Settings


class PublicViewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.app_source = (root / "app.py").read_text(encoding="utf-8")
        cls.ui_source = (root / "src" / "ui.py").read_text(encoding="utf-8")

    def test_public_settings_are_loaded(self) -> None:
        with patch.dict(
            os.environ,
            {
                "PUBLIC_MODE": "true",
                "SHOW_TECH_DETAILS": "false",
                "SHOW_ANSWER_SOURCES": "true",
            },
            clear=False,
        ):
            settings = Settings()
            self.assertTrue(settings.public_mode)
            self.assertFalse(settings.technical_details_visible)
            self.assertTrue(settings.show_answer_sources)

    def test_public_prompt_hides_internal_terms(self) -> None:
        prompt = build_system_prompt(
            2,
            "Chroma 벡터 RAG",
            public_mode=True,
        )
        self.assertIn("[공개 화면 규칙]", prompt)
        self.assertIn("내부 식별자를 나열하지 않는다", prompt)

    def test_public_ui_uses_friendly_source_label(self) -> None:
        self.assertIn("📚 답변 근거 보기", self.ui_source)
        self.assertIn("technical_details", self.ui_source)
        self.assertIn("visible=SETTINGS.technical_details_visible", self.app_source)

    def test_public_loading_message_is_user_friendly(self) -> None:
        self.assertIn("관련 학습자료를 살펴보고 있어요", self.app_source)
        self.assertNotIn("자료와 도구를 확인하고 있어요", self.app_source)


if __name__ == "__main__":
    unittest.main()
