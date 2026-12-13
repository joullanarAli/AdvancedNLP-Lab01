"""Conservative UTF-8 byte proxy, not an exact Qwen tokenizer."""
def count_tokens(text: str) -> int:
    return len(text.encode('utf-8'))


def bounded_prefix(text: str, limit: int) -> str:
    if limit < 0:
        raise ValueError('Negative limit')
    return text.encode('utf-8')[:limit].decode('utf-8', errors='ignore')
