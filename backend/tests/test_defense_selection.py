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
        }
    )

    assert defense._max_corr(history, "B", ["A"]) == pytest.approx(-1.0)  # noqa: SLF001
    assert defense._max_corr(history, "C", ["A"]) < 0.8  # noqa: SLF001
