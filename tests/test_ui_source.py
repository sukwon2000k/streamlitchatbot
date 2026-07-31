"""브라우저 보조 UI 코드가 제출용 핵심 동작을 포함하는지 정적 검사한다."""

from __future__ import annotations

import unittest
from pathlib import Path


class UISourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        root = Path(__file__).resolve().parents[1]
        cls.ui_source = (root / "src" / "ui.py").read_text(encoding="utf-8")
        cls.app_source = (root / "app.py").read_text(encoding="utf-8")

    def test_answer_button_sits_above_chat_input(self) -> None:
        self.assertIn('[data-testid="stChatInput"]', self.ui_source)
        self.assertIn("positionAboveChatInput", self.ui_source)
        self.assertIn("requiredBottom", self.ui_source)

    def test_manual_scroll_dismisses_answer_button(self) -> None:
        self.assertIn("isAtScrollEnd", self.ui_source)
        self.assertIn("isAnchorReached() || isAtScrollEnd()", self.ui_source)

    def test_quiz_uses_radio_and_auto_save_callback(self) -> None:
        self.assertIn("st.radio", self.ui_source)
        self.assertIn("on_change=on_answer_change", self.ui_source)
        self.assertIn("on_quiz_answer_change", self.app_source)

    def test_stage_setting_uses_gauge_slider(self) -> None:
        """수업 단계는 드롭다운이 아니라 가로 게이지형 슬라이더여야 한다."""
        self.assertIn("selected_level = st.select_slider(", self.app_source)
        self.assertIn('"수업 단계"', self.app_source)

    def test_streaming_does_not_force_continuous_scroll(self) -> None:
        self.assertNotIn("MutationObserver", self.ui_source)
        self.assertIn("scroll_once_to_anchor", self.app_source)


if __name__ == "__main__":
    unittest.main()
