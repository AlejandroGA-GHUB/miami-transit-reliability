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


def test_site_data_exits_3_when_nothing_is_published(monkeypatch, capsys, tmp_path) -> None:
    monkeypatch.setattr("transit_pipeline.storage.r2_store_from_env", lambda: MemoryStore())
    assert cli.main(["site-data", "--out", str(tmp_path)]) == cli.NOTHING_PUBLISHED
    assert json.loads(capsys.readouterr().out)["status"] == "nothing-published"
    assert not any(tmp_path.iterdir())


def test_daily_refuses_to_publish_outside_github_actions(monkeypatch, capsys) -> None:
    # Floating-point results differ by platform, so only the workflow's pinned environment publishes.
    store = MemoryStore()
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr("transit_pipeline.storage.r2_store_from_env", lambda: store)
    assert cli.main(["daily"]) == 2
    assert "refusing to publish" in capsys.readouterr().err
    assert not store.objects

    for argv, env in ((["daily", "--no-publish"], None), (["daily"], "true")):
        if env:
            monkeypatch.setenv("GITHUB_ACTIONS", env)
        cli.main(argv)  # gets past the guard (the empty store then has no schedule to process with)
        assert "refusing to publish" not in capsys.readouterr().err
