"""Local Temporal configuration; no credentials in workflow payloads."""
import os
from dataclasses import dataclass

@dataclass(frozen=True)
class Config:
    address: str = '127.0.0.1:7233'
    namespace: str = 'default'
    queue: str = 'lab04'

    @classmethod
    def from_env(cls):
        return cls(os.getenv('TEMPORAL_ADDRESS', '127.0.0.1:7233'),
                   os.getenv('TEMPORAL_NAMESPACE', 'default'),
                   os.getenv('TEMPORAL_TASK_QUEUE', 'lab04'))
