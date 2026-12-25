#!/usr/bin/env python3
"""Run scale-expansion offline tests without pytest (stdlib only)."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def _load_tests(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader
    spec.loader.exec_module(mod)
    return mod


def _test_enqueue_eof() -> None:
    import subprocess
    import threading
    from queue import Queue, Empty

    from pipeline_v0.src._enqueue_output import enqueue_output  # type: ignore

    proc = subprocess.Popen(
        ["echo", "one_line"],
        stdout=subprocess.PIPE,
        universal_newlines=True,
    )
    q: Queue = Queue()
    t = threading.Thread(target=enqueue_output, args=(proc.stdout, q), kwargs={"text_mode": True})
    t.start()
    proc.wait(timeout=5)
    t.join(timeout=5)
    items: list[str] = []
    for _ in range(100_000):
        try:
            items.append(q.get_nowait())
        except Empty:
            break
    assert len(items) < 10
    assert "one_line" in "".join(items)


def main() -> int:
    failed = 0
    try:
        _test_enqueue_eof()
        print("OK enqueue_eof")
    except Exception as exc:
        print(f"FAIL enqueue_eof: {exc}")
        failed += 1

    for rel in (
        "tests/test_scale_expansion.py",
        "tests/test_pod_scale_phase1.py",
        "tests/test_manifest_token_analysis.py",
    ):
        mod = _load_tests(ROOT / rel)
        for name in dir(mod):
            if not name.startswith("test_"):
                continue
            fn = getattr(mod, name)
            if not callable(fn):
                continue
            try:
                fn()
                print(f"OK {rel}::{name}")
            except Exception as exc:
                print(f"FAIL {rel}::{name}: {exc}")
                failed += 1
        for cls_name in dir(mod):
            cls = getattr(mod, cls_name)
            if not isinstance(cls, type) or not cls_name.startswith("Test"):
                continue
            inst = cls()
            for name in dir(inst):
                if name.startswith("test_"):
                    try:
                        getattr(inst, name)()
                        print(f"OK {rel}::{cls_name}.{name}")
                    except Exception as exc:
                        print(f"FAIL {rel}::{cls_name}.{name}: {exc}")
                        failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())