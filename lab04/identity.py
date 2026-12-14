"""Small deterministic payloads shared by client and activities."""
import hashlib
import json
from pathlib import PurePosixPath


def ingestion_id(path, content_hash):
    p = PurePosixPath(path)
    if ('\\' in path or ':' in path or p.is_absolute() or '..' in p.parts
            or len(p.parts) < 2 or p.parts[0] != 'input'
            or p.as_posix() != path or p.suffix.lower() not in ('.md', '.txt')):
        raise ValueError('Expected normalized input Markdown/text path')
    if len(content_hash) != 64 or any(c not in '0123456789abcdef' for c in content_hash):
        raise ValueError('Expected SHA-256 hash')
    return 'lab04-ingest-' + hashlib.sha256(json.dumps([path, content_hash]).encode()).hexdigest()
