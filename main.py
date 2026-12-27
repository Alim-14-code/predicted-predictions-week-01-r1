"""Sandbox entrypoint: validate PREDICTED.json and copy it to /output.

Offline, stdlib only, no secrets. Live trading is bot.py on the entrant's
own machine.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import sys

NONCE_RE = re.compile(r"^mf1:[a-z2-7]{40}$")


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    if not (bot_dir / "PREDICTED.json").exists():
        bot_dir = Path(__file__).resolve().parent
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    src = bot_dir / "PREDICTED.json"
    try:
        doc = json.loads(src.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"PREDICTED.json unreadable: {exc}", file=sys.stderr)
        return 1
    handle = doc.get("handle")
    order = doc.get("order") or {}
    receipt = doc.get("receipt") or {}
    nonce = order.get("client_order_id") or receipt.get("client_order_id") or ""
    if not handle or not isinstance(order, dict) or not receipt.get("signature"):
        print("PREDICTED.json missing handle/order/signed receipt", file=sys.stderr)
        return 1
    if nonce and not NONCE_RE.match(str(nonce)):
        print("PREDICTED.json bind nonce malformed", file=sys.stderr)
        return 1
    output_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, output_dir / "PREDICTED.json")
    print(f"copied PREDICTED.json for @{handle} to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
