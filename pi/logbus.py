"""Tiny log fan-out.

Anything that calls logbus.log() prints to stdout (terminal / journald) AND is
delivered to every registered sink — e.g. the web console's SSE stream. This
lets the audio engine and buttons report events without importing the web layer
(which would be a circular dependency).
"""
import threading

_sinks = []
_lock = threading.Lock()


def add_sink(fn):
    """Register a callback fn(msg) to receive every logged message."""
    with _lock:
        if fn not in _sinks:
            _sinks.append(fn)


def log(msg):
    msg = str(msg)
    print(msg)
    with _lock:
        sinks = list(_sinks)
    for fn in sinks:
        try:
            fn(msg)
        except Exception:
            pass
