#!/usr/bin/env python3
"""Minimal standalone re-analyzer — copy next to a trial .zip on any machine (Python 3.10+).

Usage:
  python3 analyze_trial_bundle_standalone.py trial.zip
  python3 analyze_trial_bundle_standalone.py unpacked_bundle_dir/

Requires trial_log_bundle.py in the same directory (copy from pipeline_v0/src/trial_log_bundle.py).
Or run from repo: python3 -m pipeline_v0.src.analyze_trial_bundle summarize --bundle trial.zip
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SRC = SCRIPT_DIR.parent / "src"
if str(SRC.parent) not in sys.path:
    sys.path.insert(0, str(SRC.parent.parent))

from pipeline_v0.src.trial_log_bundle import ZipTrialBundle, TrialBundle, analyze_bundle  # noqa: E402


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: analyze_trial_bundle_standalone.py <trial.zip|bundle_dir>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1]).resolve()
    if path.is_dir():
        bundle = TrialBundle.open_directory(path)
    elif path.is_file() and path.suffix.lower() == ".zip":
        bundle = ZipTrialBundle.open_zip(path)
    else:
        print("expected .zip or directory", file=sys.stderr)
        return 1
    print(json.dumps(analyze_bundle(bundle), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())