
"""
Verify automatic pre-model hook execution within one ReAct turn.

No external LLM, Elasticsearch, or network access is required.
"""

from typing import Any

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent


class ToolCallingFakeModel(FakeMessagesListChatModel):
    """Deterministic model supporting the tool-binding interface."""

    def bind_tools(self, tools, **kwargs: Any):
        return self


def test_automatic_pre_model_hook():
    hook_events = []
    tool_events = []

    @tool
    def add_numbers(a: int, b: int) -> int:
        """Add two integers."""
        tool_events.append((a, b))
        return a + b

    def pre_model_hook(state):
        messages = state["messages"]

        event = {
            "hook_number": len(hook_events) + 1,
            "message_count": len(messages),
            "message_types": [
                message.type for message in messages
            ],
        }

        hook_events.append(event)
        print("[HOOK]", event)

        return {"llm_input_messages": messages}

    model = ToolCallingFakeModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "add_numbers",
                        "args": {"a": 2, "b": 3},
                        "id": "call_001",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="The result is 5."
            ),
        ]
    )

    agent = create_react_agent(
        model=model,
        tools=[add_numbers],
        pre_model_hook=pre_model_hook,
        version="v2",
    )

    result = agent.invoke(
        {
            "messages": [
                HumanMessage(content="Calculate 2 + 3.")
            ]
        }
    )

    messages = result["messages"]

    # One user turn requires two model calls.
    assert len(hook_events) == 2

    # The first hook runs before the initial model call.
    assert hook_events[0]["message_types"] == ["human"]

    # The second hook sees the completed tool interaction.
    assert hook_events[1]["message_types"] == [
        "human",
        "ai",
        "tool",
    ]

    # Verify that the tool executed exactly once.
    assert tool_events == [(2, 3)]

    # Verify tool-call/result pairing.
    tool_messages = [
        message
        for message in messages
        if isinstance(message, ToolMessage)
    ]

    assert len(tool_messages) == 1
    assert tool_messages[0].tool_call_id == "call_001"
    assert tool_messages[0].content == "5"

    # Verify final response.
    assert messages[-1].content == "The result is 5."

    print("\n=== Hook verification ===")
    print("User turns: 1")
    print("Model calls: 2")
    print("Automatic hook invocations:", len(hook_events))
    print("Tool executions:", len(tool_events))
    print("Tool-call/result pairing: PASSED")
    print("Final response:", messages[-1].content)
    print("ALL HOOK ASSERTIONS PASSED")


if __name__ == "__main__":
    test_automatic_pre_model_hook()
