"""Durable model-attempt accounting; call only from trusted harness code."""
from harness.state_store import StateStore


class BudgetManager:
    def __init__(self, store: StateStore, task_id: str):
        self.store = store
        self.task_id = task_id

    def get_remaining_tokens(self) -> int:
        state = self.store.load_task(self.task_id)
        return max(0, state.spec.limits.max_total_tokens - state.usage.committed_tokens)

    def reserve_model_call(self, operation_key: str, *, input_tokens: int,
                           compaction: bool = False):
        return self.store.reserve_model_call(self.task_id, operation_key,
                                             input_tokens=input_tokens,
                                             compaction=compaction)

    def reconcile_model_call(self, operation_key: str, **kwargs):
        return self.store.reconcile_model_call(self.task_id, operation_key, **kwargs)

    def recover_model_reservations(self):
        """Only call after confirming the previous worker is no longer active."""
        return self.store.recover_model_reservations(self.task_id)

    def begin_step(self, operation_key: str):
        return self.store.begin_action(self.task_id, operation_key, "step", {})

    def begin_tool_call(self, operation_key: str, tool_name: str):
        return self.store.begin_action(self.task_id, operation_key, "tool", {"tool_name": tool_name})

    def begin_search_request(self, operation_key: str, query: str):
        return self.store.begin_action(self.task_id, operation_key, "search", {"query": query})

    def begin_http_request(self, operation_key: str, url: str):
        return self.store.begin_action(self.task_id, operation_key, "http", {"url": url})

    def finish_action(self, operation_key: str, *, error: str | None = None):
        return self.store.finish_action(self.task_id, operation_key, error=error)

    def recover_actions(self):
        return self.store.recover_actions(self.task_id)
