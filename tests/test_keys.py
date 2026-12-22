from jarvis.keys import extract_key, mask

K = "sk-ant-api03-" + "Ab1_-" * 18


def test_extract_key_from_messy_paste():
    assert extract_key(K) == K
    assert extract_key(f'  "{K}"\r\n') == K
    assert extract_key(f"ANTHROPIC_API_KEY={K}") == K
    assert extract_key("") is None and extract_key(None) is None
    assert extract_key("sk-ant-short") is None
    assert extract_key("hello") is None


def test_mask_hides_key():
    m = mask(K)
    assert K not in m and m.startswith("sk-ant-api") and str(len(K)) in m
