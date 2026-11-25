import re
from datetime import UTC, datetime
from pathlib import Path

from transit_pipeline.agencies import AGENCIES, VP_20S_FROM

COLLECTOR_CONFIG = Path(__file__).resolve().parents[2] / "collector" / "src" / "config.ts"


def test_the_20_second_switch_matches_the_collector() -> None:
    m = re.search(r"VP_20S_FROM = Date\.UTC\((\d+), (\d+), (\d+), (\d+), (\d+), (\d+)\)", COLLECTOR_CONFIG.read_text())
    assert m, "VP_20S_FROM not found in collector/src/config.ts"
    y, mo, d, h, mi, s = map(int, m.groups())
    assert datetime(y, mo + 1, d, h, mi, s, tzinfo=UTC) == VP_20S_FROM  # Date.UTC months count from 0


def test_feed_cadences() -> None:
    vp, tu = AGENCIES["miami"].feeds
    assert vp.seconds_at(datetime(2026, 11, 27, 4, 59, tzinfo=UTC)) == (0,)
    assert vp.seconds_at(VP_20S_FROM) == (0, 20, 40)
    assert tu.seconds_at(VP_20S_FROM) == (0,)
