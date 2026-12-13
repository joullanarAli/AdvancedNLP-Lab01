"""Bound a complete batch before delivering any result to the model."""
from dataclasses import dataclass
from harness.token_counter import count_tokens, bounded_prefix


@dataclass(frozen=True)
class ToolOutput:
    operation_key: str
    source: str
    text: str


class OutputLimitError(RuntimeError):
    pass


class OutputController:
    def __init__(self, artifacts, limits):
        self.artifacts = artifacts
        self.limits = limits

    def bound_step(self, outputs):
        outputs = list(outputs)
        ids = [self.artifacts.put(o.operation_key, o.source, o.text) for o in outputs]
        headers = [f'Artifact {aid}; bytes={count_tokens(o.text)}; use artifact_read/search for more.\n' for aid,o in zip(ids,outputs)]
        caps = [min(self.limits.max_tool_output_tokens, count_tokens(h)+count_tokens(o.text)+30) for h,o in zip(headers,outputs)]
        minimum = [count_tokens(h)+30 for h in headers]
        if any(m>c for m,c in zip(minimum,caps)) or sum(minimum)>self.limits.max_step_output_tokens:
            raise OutputLimitError('References cannot fit; full artifacts saved; pause before model call')
        remaining = self.limits.max_step_output_tokens-sum(minimum)
        results = []
        for i,(o,aid,h) in enumerate(zip(outputs,ids,headers)):
            allowance = min(caps[i]-minimum[i], remaining//(len(outputs)-i))
            excerpt = bounded_prefix(o.text, allowance)
            remaining -= count_tokens(excerpt)
            status = '[offloaded]\n' if excerpt != o.text else '[complete]\n'
            message = h+status+excerpt
            results.append({'operation_key':o.operation_key,'artifact_id':aid,'text':message,'tokens':count_tokens(message),'offloaded':excerpt!=o.text})
        return results
