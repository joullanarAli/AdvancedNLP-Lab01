"""Trusted execution helpers. Async callbacks must not hide internal retries."""
import asyncio
import time
from pathlib import Path, PureWindowsPath
from harness.task import TaskStatus
from harness.state_store import BudgetExceededError, StateStoreError


def resolve_workspace_path(root, relative):
    root = Path(root).resolve(strict=True)
    if not isinstance(relative, str) or not relative or '\x00' in relative:
        raise ValueError('Invalid path')
    p = PureWindowsPath(relative)
    if p.anchor or Path(relative).is_absolute() or '..' in p.parts or ':' in relative:
        raise ValueError('Absolute paths and traversal forbidden')
    target = root.joinpath(*p.parts).resolve()
    if not target.is_relative_to(root):
        raise ValueError('Path escapes task root')
    return target


class ExecutionGuardrails:
    def __init__(self, budget):
        self.budget = budget
        self.store = budget.store
        self.task_id = budget.task_id
        self._lock = asyncio.Lock()

    def _running(self):
        state = self.store.load_task(self.task_id)
        if state.status != TaskStatus.RUNNING:
            raise StateStoreError('Task is not running')
        if state.usage.elapsed_seconds >= state.spec.limits.max_runtime_seconds:
            self.store.transition(self.task_id, TaskStatus.PAUSED, reason='Runtime budget exhausted')
            raise BudgetExceededError('Runtime budget exhausted')
        return state

    async def run_action(self, kind, key, request, callback, *, retry_safe=False):
        """One worker, cooperative async callback; retry only explicitly safe actions."""
        async with self._lock:
            state = self._running()
            limits = state.spec.limits
            attempts = limits.max_retries + 1 if retry_safe else 1
            for i in range(attempts):
                state = self._running()
                remaining = state.spec.limits.max_runtime_seconds - state.usage.elapsed_seconds
                timeout = min(remaining, limits.http_timeout_seconds if kind in ('http','search') else limits.tool_timeout_seconds)
                attempt_key = f'{key}:attempt:{i}'
                authorization = self.store.begin_action(self.task_id, attempt_key, kind,
                    {**request, 'logical_key': key, 'retry': i > 0})
                if not authorization['created']:
                    raise StateStoreError('Existing attempt must not be replayed')
                start = time.monotonic()
                accounted_before = self.store.load_task(self.task_id).usage.elapsed_seconds
                error = None
                try:
                    result = await asyncio.wait_for(callback(), timeout=timeout)
                except BaseException as exc:
                    error = exc
                finally:
                    self.store.finish_action(self.task_id, attempt_key, error=None if error is None else type(error).__name__)
                    nested = self.store.load_task(self.task_id).usage.elapsed_seconds - accounted_before
                    self.store.record_elapsed(self.task_id, max(0.0, time.monotonic() - start - nested))
                if error is None:
                    return result
                if isinstance(error, asyncio.CancelledError):
                    if self.store.load_task(self.task_id).status == TaskStatus.RUNNING:
                        self.store.transition(self.task_id, TaskStatus.PAUSED, reason='Execution cancelled')
                    raise error
                if not isinstance(error, (TimeoutError, OSError)) or i + 1 == attempts:
                    raise error
                state = self._running()
                delay = min(limits.retry_backoff_seconds * 2 ** min(i, 30),
                            state.spec.limits.max_runtime_seconds - state.usage.elapsed_seconds)
                start = time.monotonic()
                try:
                    await asyncio.sleep(delay)
                finally:
                    self.store.record_elapsed(self.task_id, time.monotonic() - start)
