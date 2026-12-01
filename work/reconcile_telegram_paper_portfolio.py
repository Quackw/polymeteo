#!/usr/bin/env python3
"""Reconcile Telegram paper entries against a frozen resolution cache."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis.telegram_paper_reconciliation import build_reconciliation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paper-pnl", type=Path, required=True)
    parser.add_argument("--resolution-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    paper = json.loads(args.paper_pnl.read_text(encoding="utf-8"))
    cache = json.loads(args.resolution_cache.read_text(encoding="utf-8"))
    payload = build_reconciliation(paper, cache)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    incoming = args.output.with_name(args.output.name + ".incoming")
    incoming.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(incoming, args.output)
    print(json.dumps(payload["summary"], ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
