"""Transient snapshots for local chat. Never persist partial replies."""
from contextlib import contextmanager
from threading import Lock

_guard = Lock()
_live = {}


def snapshot(key):
    with _guard:
        return _live.get(key)


def clear(key):
    with _guard:
        _live.pop(key, None)


@contextmanager
def stream(key, member):
    if not key:
        yield None
        return
    token = object()

    def publish(text):
        with _guard:
            if _live.get(key, (None,))[0] is token:
                _live[key] = (token, member, text)

    with _guard:
        _live[key] = (token, member, '')
    try:
        yield publish
    finally:
        with _guard:
            if _live.get(key, (None,))[0] is token:
                del _live[key]
