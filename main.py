"""Sandbox entrypoint for predicted-perps-week-01 (Python 3.13, stdlib only).

Copies PREDICTED.json from the repository root to /output/PREDICTED.json.
The live funding-carry bot is bot.py and runs outside the sandbox; the
sandbox itself has no network and env_secrets: false.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    dst = output_dir / "PREDICTED.json"
    try:
        payload = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"PREDICTED.json unreadable in {bot_dir}: {exc}", file=sys.stderr)
        return 1
    if not payload.get("handle") or not payload.get("receipt"):
        print("PREDICTED.json missing handle/receipt bind fields", file=sys.stderr)
        return 1
    try:
        shutil.copyfile(src, dst)
    except OSError as exc:
        print(f"PREDICTED.json could not be copied from {bot_dir}: {exc}", file=sys.stderr)
        return 1
    print(f"copied PREDICTED.json ({dst.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
