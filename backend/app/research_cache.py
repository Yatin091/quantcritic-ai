"""Bounded per-run exact-prefix cache; no full-history precomputation or disk writes."""

from collections import OrderedDict
from contextvars import ContextVar
from contextlib import contextmanager

active_cache = ContextVar("research_feature_cache", default=None)


class FeatureCache:
    def __init__(self, limit=48 * 1024 * 1024):
        self.limit = limit
        self.bytes = 0
        self.items = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.instrument_metadata = {}

    @contextmanager
    def activate(self):
        token = active_cache.set(self)
        try:
            yield
        finally:
            active_cache.reset(token)

    def get(self, key, compute):
        if key in self.items:
            self.hits += 1
            self.items.move_to_end(key)
            return self.items[key][0]
        self.misses += 1
        data = compute()
        size = sum(v.nbytes for v in data.values())
        if size <= self.limit:
            while self.items and self.bytes + size > self.limit:
                _, (_, n) = self.items.popitem(last=False)
                self.bytes -= n
            self.items[key] = (data, size)
            self.bytes += size
        return data

    def stats(self):
        return {
            "feature_cache_hits": self.hits,
            "feature_cache_misses": self.misses,
            "cache_limit_bytes": self.limit,
            "retained_array_bytes": self.bytes,
            "scope": "Exact candle prefixes, within this research run only",
        }
