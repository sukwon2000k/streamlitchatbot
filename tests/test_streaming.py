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


class FakeAgentWithRawToolMessage:
    def stream(self, *_args, **_kwargs):
        # 실제 LangGraph 환경처럼 Tool 원문이 messages 스트림에 섞여 들어오는 경우
        yield {
            "type": "messages",
            "data": (
                FakeMessage(
                    message_type="tool",
                    content="[검색 자료 1] 내부 RAG 원문",
                    name="search_sqld_knowledge",
                ),
                {"langgraph_node": "tools"},
            ),
        }
        yield {
            "type": "messages",
            "data": (
                FakeMessage(
                    message_type="ai",
                    text="윈도우 함수는 각 행을 유지하며 계산합니다.",
                ),
                {"langgraph_node": "model"},
            ),
        }


class FakeAgentWithToolTypeWithoutMetadata:
    def stream(self, *_args, **_kwargs):
        # metadata가 없어도 token.type이 tool이면 숨겨야 한다.
        yield {
            "type": "messages",
            "data": (
                FakeMessage(
                    message_type="tool",
                    content="[검색 자료 2] 노출되면 안 됨",
                ),
                {},
            ),
        }
        yield {
            "type": "messages",
            "data": (FakeMessage(message_type="ai", text="최종 답변"), {}),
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

    def test_tool_message_is_not_streamed_to_user(self) -> None:
        stream, holder = stream_agent(
            FakeAgentWithRawToolMessage(),
            user_text="윈도우 함수 설명",
            thread_id="tool-hidden-thread",
        )
        output = "".join(stream)
        self.assertEqual(output, "윈도우 함수는 각 행을 유지하며 계산합니다.")
        self.assertNotIn("검색 자료", output)
        self.assertEqual(holder["answer"], output)

    def test_tool_type_is_hidden_even_without_node_metadata(self) -> None:
        stream, holder = stream_agent(
            FakeAgentWithToolTypeWithoutMetadata(),
            user_text="설명",
            thread_id="tool-type-hidden-thread",
        )
        output = "".join(stream)
        self.assertEqual(output, "최종 답변")
        self.assertNotIn("검색 자료", output)
        self.assertEqual(holder["answer"], output)


if __name__ == "__main__":
    unittest.main()
