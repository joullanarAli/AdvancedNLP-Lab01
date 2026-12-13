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