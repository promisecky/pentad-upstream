"""防御候选的相关性去重口径。"""

from __future__ import annotations

import pandas as pd
import pytest

from pages.daily.review import defense


def test_max_corr_treats_negative_correlation_as_diversification() -> None:
    """负相关是分散，不是重复；只有正相关 >0.8 才应跳过。"""
    history = pd.DataFrame(
        {
            "A": [0.01 if i % 2 else -0.01 for i in range(80)],
            "B": [-0.01 if i % 2 else 0.01 for i in range(80)],
            "C": ([0.01, 0.01, -0.01, -0.01] * 20),
            "D": [0.01 if i % 2 else -0.01 for i in range(80)],
        }
    )

    # 负相关没有正相关对手，按 0 处理，不应触发 >0.8 的跳过。
    value, with_code = defense._max_corr_with(history, "B", ["A"])  # noqa: SLF001
    assert value == 0.0
    assert with_code is None
    value, _ = defense._max_corr_with(history, "C", ["A"])  # noqa: SLF001
    assert value < 0.8

    # 正相关仍要能指出和谁相关。
    value, with_code = defense._max_corr_with(history, "D", ["A"])  # noqa: SLF001
    assert value == pytest.approx(1.0)
    assert with_code == "A"
