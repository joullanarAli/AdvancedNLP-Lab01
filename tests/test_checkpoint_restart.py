
"""
Verify durable SQLite checkpoints across independent processes.

No external LLM, Elasticsearch, or network access is required.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import (
    FakeMessagesListChatModel,
)
from langchain_core.messages import (
    AIMessage,
    HumanMessage,
)
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.prebuilt import create_react_agent


THREAD_ID = "lab02-checkpoint-test"

CONTROL_FACT = "The control identifier is SEARCH-742."

CONTROL_CONSTRAINT = "Use only verified evidence."


class CheckpointFakeModel(FakeMessagesListChatModel):
    """Deterministic model with a tool-binding interface."""

    def bind_tools(self, tools, **kwargs: Any):
        return self


def run_worker(mode: str, db_path: str):
    """Run one stage in an independent Python process."""

    config = {
        "configurable": {
            "thread_id": THREAD_ID
        }
    }

    hook_events = []

    def pre_model_hook(state):
        messages = state["messages"]

        hook_events.append({
            "message_count": len(messages),
            "message_types": [
                message.type for message in messages
            ],
        })

        return {"llm_input_messages": messages}

    if mode == "start":
        response = "Initial progress saved."

    elif mode == "resume":
        response = "Continued from saved progress."

    else:
        raise ValueError(f"Unknown mode: {mode}")

    model = CheckpointFakeModel(
        responses=[AIMessage(content=response)]
    )

    with SqliteSaver.from_conn_string(db_path) as saver:

        agent = create_react_agent(
            model=model,
            tools=[],
            pre_model_hook=pre_model_hook,
            checkpointer=saver,
            version="v2",
        )

        if mode == "start":

            result = agent.invoke(
                {
                    "messages": [
                        HumanMessage(
                            content=(
                                CONTROL_FACT
                                + "\n"
                                + CONTROL_CONSTRAINT
                            )
                        )
                    ]
                },
                config=config,
            )

            assert len(result["messages"]) == 2

            print(json.dumps({
                "stage": "start",
                "thread_id": THREAD_ID,
                "message_count": len(result["messages"]),
                "checkpoint_saved": True,
                "hook_calls": len(hook_events),
            }))

        else:

            # Recover state before adding any new input.
            snapshot = agent.get_state(config)

            restored = snapshot.values["messages"]

            assert len(restored) == 2
            assert CONTROL_FACT in restored[0].content
            assert CONTROL_CONSTRAINT in restored[0].content
            assert restored[1].content == (
                "Initial progress saved."
            )

            result = agent.invoke(
                {
                    "messages": [
                        HumanMessage(
                            content="Continue the previous task."
                        )
                    ]
                },
                config=config,
            )

            messages = result["messages"]

            assert len(messages) == 4

            assert CONTROL_FACT in messages[0].content
            assert CONTROL_CONSTRAINT in messages[0].content

            assert messages[-1].content == (
                "Continued from saved progress."
            )

            print(json.dumps({
                "stage": "resume",
                "thread_id": THREAD_ID,
                "restored_messages": len(restored),
                "final_message_count": len(messages),
                "control_fact_retained": True,
                "control_constraint_retained": True,
                "hook_calls": len(hook_events),
                "final_response": messages[-1].content,
            }))


def test_checkpoint_survives_process_restart(tmp_path):

    db_path = tmp_path / "checkpoints.sqlite"
    script_path = Path(__file__).resolve()

    # Process 1: create and persist graph state.
    first = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "start",
            str(db_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    first_result = json.loads(first.stdout.strip())

    assert first_result["checkpoint_saved"]
    assert first_result["message_count"] == 2
    assert first_result["hook_calls"] == 1

    assert db_path.exists()
    assert db_path.stat().st_size > 0

    print("[PROCESS 1]", first_result)
    print("Checkpoint database created.")
    print("First process exited successfully.")

    # Process 2: open the same database and thread.
    second = subprocess.run(
        [
            sys.executable,
            str(script_path),
            "resume",
            str(db_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    second_result = json.loads(second.stdout.strip())

    assert (
        second_result["thread_id"]
        == first_result["thread_id"]
    )

    assert second_result["restored_messages"] == 2
    assert second_result["final_message_count"] == 4
    assert second_result["control_fact_retained"]
    assert second_result["control_constraint_retained"]
    assert second_result["hook_calls"] == 1

    print("[PROCESS 2]", second_result)

    print("\n=== Restart verification ===")
    print("Independent Python processes: 2")
    print("Persistent SQLite database: PASSED")
    print("Same thread ID: PASSED")
    print("History restoration: PASSED")
    print("Control fact retention: PASSED")
    print("User constraint retention: PASSED")
    print("Continuation: PASSED")
    print("ALL CHECKPOINT ASSERTIONS PASSED")


if __name__ == "__main__":
    run_worker(sys.argv[1], sys.argv[2])
