#!/usr/bin/env python3
"""Copy PREDICTED.json to output directory for make.fun submission."""

import json
import os
import shutil
import sys


def main() -> None:
    src = os.path.join(os.path.dirname(__file__), "PREDICTED.json")
    if not os.path.exists(src):
        sys.exit("ERROR: PREDICTED.json not found next to main.py")

    with open(src, "r") as f:
        data = json.load(f)

    handle = data.get("handle", "")
    if not handle or handle != "asep-steady-favorites":
        sys.exit(f"ERROR: handle must be 'asep-steady-favorites', got '{handle}'")

    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, "PREDICTED.json")
    shutil.copy2(src, dst)

    print(f"Copied PREDICTED.json ({handle}) -> {dst}")


if __name__ == "__main__":
    main()
