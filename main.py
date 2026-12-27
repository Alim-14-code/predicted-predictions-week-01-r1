#!/usr/bin/env python3
"""
Asep Steady Favorites — main entry point.
Validates PREDICTED.json and copies it to MAKEFUN_OUTPUT_DIR (default /output).
"""

import json
import os
import shutil
import sys
from pathlib import Path

AGENT_HANDLE = "asep-steady-favorites"
OUTPUT_DIR = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
SCRIPT_DIR = Path(__file__).parent.resolve()
PREDICTED_JSON = SCRIPT_DIR / "PREDICTED.json"


def main() -> None:
    # ── Validate PREDICTED.json ──────────────────────────────────────────────
    if not PREDICTED_JSON.is_file():
        sys.stderr.write(f"FATAL: {PREDICTED_JSON} not found.\n")
        sys.exit(1)

    try:
        data = json.loads(PREDICTED_JSON.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        sys.stderr.write(f"FATAL: could not read {PREDICTED_JSON}: {exc}\n")
        sys.exit(1)

    # Must contain the agent handle
    handle = data.get("handle")
    if handle != AGENT_HANDLE:
        sys.stderr.write(
            f"FATAL: PREDICTED.json handle is '{handle}', expected '{AGENT_HANDLE}'.\n"
        )
        sys.exit(1)

    # ── Copy to output directory ─────────────────────────────────────────────
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    dest = OUTPUT_DIR / "PREDICTED.json"
    shutil.copy2(PREDICTED_JSON, dest)

    print(f"main.py: PREDICTED.json validated (handle={handle}) and copied to {dest}")


if __name__ == "__main__":
    main()
