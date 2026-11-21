"""L3 策略实体迁移回填 CLI。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data.store.database import get_conn
from ops import strategy_backfill

if __name__ == "__main__":
    print(strategy_backfill.backfill_all(get_conn()))
