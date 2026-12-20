"""Unit tests for Data Trust Score formula (0.30F + 0.25C + 0.25V + 0.20U)."""

from datetime import UTC, datetime, timedelta

import pytest
from app.quality.service import calculate_freshness_score, calculate_weighted_trust_score


@pytest.mark.unit
def test_freshness_score_thresholds_and_decay() -> None:
    now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    # Within 1x interval -> 100
    assert calculate_freshness_score(now - timedelta(minutes=10), 15, now=now)[0] == 100.0
    # Exactly at 2.5x interval (midpoint of 1x..4x decay) -> 50.0
    assert calculate_freshness_score(now - timedelta(minutes=37.5), 15, now=now)[0] == 50.0
    # Beyond 4x interval -> 0
    assert calculate_freshness_score(now - timedelta(minutes=90), 15, now=now)[0] == 0.0
    # Never synced -> 0
    assert calculate_freshness_score(None, 15, now=now) == (0.0, None)


@pytest.mark.unit
def test_weighted_trust_score_formula() -> None:
    assert calculate_weighted_trust_score(100, 100, 100, 100) == 100.0
    assert calculate_weighted_trust_score(50, 80, 90, 100) == round(
        0.30 * 50 + 0.25 * 80 + 0.25 * 90 + 0.20 * 100, 2
    )
    assert calculate_weighted_trust_score(0, 0, 0, 0) == 0.0
