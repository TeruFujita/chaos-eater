"""Minimal copy of enqueue_output for offline tests (avoids heavy chaos_eater imports)."""

from __future__ import annotations

from queue import Queue
from typing import Any


def enqueue_output(out: Any, queue: Queue, *, text_mode: bool = True) -> None:
    sentinel: str | bytes = "" if text_mode else b""
    for line in iter(out.readline, sentinel):
        queue.put(line)
    out.close()