#!/usr/bin/env python3
"""Forward-only station-day owner using the proven v2 upgrade lifecycle.

The source strategies remain signal/execution evidence only.  Capital is
owned here once per settlement-station local day.  A later exact reached
bucket can replace the active token only after the old position has a full
causal bid exit; the inherited execution receipt already contains adaptive
minimum sizing performed after weather selection.
"""
from __future__ import annotations

from work import build_unified_opportunity_lifecycle_v2 as owner

load_contract = owner.load_contract


if __name__ == "__main__":
    raise SystemExit(owner.main())
