import json
from datetime import UTC, datetime

from transit_pipeline import cli
from transit_pipeline.storage import MemoryStore, StoredObject


def test_compact_reports_nothing_pending_per_feed(monkeypatch, capsys) -> None:
    store = MemoryStore()
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    store.objects[f"raw/miami/vehicle-positions/{today}/000000.pb"] = StoredObject(b"x")
    monkeypatch.setattr("transit_pipeline.storage.r2_store_from_env", lambda: store)

    assert cli.main(["compact"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(r["feed"], r["status"]) for r in lines] == [
        ("vehicle-positions", "nothing-pending"),
        ("trip-updates", "nothing-pending"),
    ]
    assert f"raw/miami/vehicle-positions/{today}/000000.pb" in store.objects
