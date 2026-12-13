import pytest
from harness.token_counter import count_tokens,bounded_prefix

@pytest.mark.parametrize('text',['hello','مرحبا','你好','😀',''])
def test_prefix(text):
    for n in range(count_tokens(text)+1):
        p=bounded_prefix(text,n)
        assert text.startswith(p) and count_tokens(p)<=n
