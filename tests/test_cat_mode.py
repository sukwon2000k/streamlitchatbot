from __future__ import annotations

import unittest

from src.agent_service import build_system_prompt
from src.cat_mode import catify_markdown, is_cat_disable_command, is_cat_trigger


class CatModeTests(unittest.TestCase):
    def test_trigger_and_disable_commands(self) -> None:
        self.assertTrue(is_cat_trigger("야옹!"))
        self.assertTrue(is_cat_trigger(" meow "))
        self.assertFalse(is_cat_trigger("야옹 설명해줘"))
        self.assertTrue(is_cat_disable_command("고양이 모드 꺼줘"))

    def test_catify_preserves_code(self) -> None:
        source = (
            "정규화는 중복을 줄이는 과정입니다.\n\n"
            "`SELECT`는 SQL 키워드입니다.\n\n"
            "```sql\nSELECT * FROM T;\n```"
        )
        result = catify_markdown(source)
        self.assertIn("과정입니다냥.", result)
        self.assertIn("`SELECT`", result)
        self.assertIn("```sql\nSELECT * FROM T;\n```", result)

    def test_agent_prompt_has_optional_cat_rules(self) -> None:
        normal = build_system_prompt(1, "test", cat_mode=False)
        cat = build_system_prompt(1, "test", cat_mode=True)
        self.assertNotIn("[고양이 모드]", normal)
        self.assertIn("[고양이 모드]", cat)
        self.assertIn("문제 본문과 선택지는 원문 그대로", cat)


if __name__ == "__main__":
    unittest.main()
