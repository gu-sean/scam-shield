from app.services import TtlCache


def test_full_cache_evicts_oldest_only_for_new_keys():
    cache = TtlCache(ttl_seconds=60, max_items=2)
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("b", 3)  # 있는 키를 덮어쓰면 다른 키를 밀어내지 않는다
    assert cache.get("a") == 1
    assert cache.get("b") == 3
    cache.set("c", 4)  # 새 키는 가장 먼저 넣은 a를 밀어낸다
    assert cache.get("a") is None
    assert cache.get("c") == 4


def test_expired_item_is_gone():
    cache = TtlCache(ttl_seconds=60)
    cache.set("a", 1, ttl_seconds=-1)
    assert cache.get("a") is None
