from __future__ import annotations

import unittest

from src.agent_service import stream_agent


class FakeMessage:
    def __init__(
        self,
        *,
        message_type: str,
        content: str = "",
        text: str = "",
        name: str = "",
        tool_calls: list[dict] | None = None,
        tool_call_chunks: list[dict] | None = None,
    ) -> None:
        self.type = message_type
        self.content = content
        self.text = text
        self.name = name
        self.tool_calls = tool_calls or []
        self.tool_call_chunks = tool_call_chunks or []


class FakeAgent:
    def stream(self, *_args, **_kwargs):
        yield {
            "type": "updates",
            "data": {
                "model": {
                    "messages": [
                        FakeMessage(
                            message_type="ai",
                            tool_calls=[
                                {"name": "search_sqld_knowledge", "args": {"query": "정규화"}}
                            ],
                        )
                    ]
                }
            },
        }
        yield {
            "type": "updates",
            "data": {
                "tools": {
                    "messages": [
                        FakeMessage(
                            message_type="tool",
                            name="search_sqld_knowledge",
                            content="검색 결과 4개",
                        )
                    ]
                }
            },
        }
        yield {
            "type": "messages",
            "data": (FakeMessage(message_type="ai", text="정규화는 "), {}),
        }
        yield {
            "type": "messages",
            "data": (FakeMessage(message_type="ai", text="중복을 줄인다."), {}),
        }


class StreamingTests(unittest.TestCase):
    def test_agent_token_stream_and_trace(self) -> None:
        stream, holder = stream_agent(
            FakeAgent(),
            user_text="정규화 설명",
            thread_id="test-thread",
        )
        output = "".join(stream)
        self.assertEqual(output, "정규화는 중복을 줄인다.")
        self.assertEqual(holder["answer"], output)
        self.assertTrue(
            any(row["tool"] == "search_sqld_knowledge" for row in holder["trace"])
        )


if __name__ == "__main__":
    unittest.main()
