"""Phase 1 分析层回填 CLI。"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domains.shared.db import get_conn
from pipelines.build import macro_facts as analytics_backfill


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2015-01-01")
    parser.add_argument("--end", default=None)
    args = parser.parse_args()
    print(analytics_backfill.rebuild(get_conn(), start=args.start, end=args.end))


if __name__ == "__main__":
    main()
