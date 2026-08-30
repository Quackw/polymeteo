from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import tarfile


ROOT = Path(__file__).resolve().parents[1]


def load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


publisher = load(
    "publish_source_high_water_receipt",
    "deploy/bin/publish_source_high_water_receipt.py",
)
puller = load(
    "pull_source_high_water_receipt",
    "deploy/bin/pull_source_high_water_receipt.py",
)


def receipt() -> dict:
    return {
        "schema_version": "source_high_water_receipt_v1",
        "receipt_id": "a" * 64,
        "station": "UUWW",
        "local_date": "2026-08-29",
        "previous_max_c": 16.0,
        "new_max_c": 17.0,
        "source_observation_id": "obs",
        "source_first_seen_at_utc": "2026-08-29T07:35:04+00:00",
        "source_persisted_at_utc": "2026-08-29T07:35:05+00:00",
        "source_first_seen_status": "PROVEN",
        "source_observation": {"icao": "UUWW", "temp_c": 17.0},
        "safety": {
            "paper_only": True,
            "decision_influence": False,
            "orders_sent": False,
            "live_changed": False,
            "risk_changed": False,
            "telegram_sent": False,
        },
    }


def test_publish_and_pull_preserve_one_immutable_receipt(tmp_path: Path) -> None:
    source = tmp_path / "source.json"
    source.write_text(json.dumps(receipt()))
    publish_root = tmp_path / "published"
    ready = tmp_path / "ready.json"

    manifest = publisher.publish(source, publish_root, ready)
    remote = publish_root / f"{receipt()['receipt_id']}.json"
    output = tmp_path / "output"
    result = puller.install_receipt(manifest, remote, output)
    replay = puller.install_receipt(manifest, remote, output)

    assert result["new_receipt"] is True
    assert replay["new_receipt"] is False
    assert json.loads((output / "latest.json").read_text())["receipt_id"] == (
        receipt()["receipt_id"]
    )
    assert result["trading_mutations"] == 0


def test_index_and_archive_batch_preserve_every_immutable_receipt(
    tmp_path: Path,
) -> None:
    publish_root = tmp_path / "published"
    ready = tmp_path / "ready.json"
    index = tmp_path / "index.json"
    manifests = []
    for offset, marker in enumerate(("a", "b", "c")):
        value = receipt()
        value["receipt_id"] = marker * 64
        value["station"] = f"K{offset}AA"
        source = tmp_path / f"source-{marker}.json"
        source.write_text(json.dumps(value))
        manifests.append(publisher.publish(source, publish_root, ready, index))

    indexed = puller.validate_index(json.loads(index.read_text()))
    archive_path = tmp_path / "receipts.tar"
    with tarfile.open(archive_path, "w") as archive:
        for manifest in indexed:
            path = publish_root / f"{manifest['receipt_id']}.json"
            data = path.read_bytes()
            member = tarfile.TarInfo(str(manifest["remote_path"]))
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))

    output = tmp_path / "output"
    output.mkdir()
    result = puller.install_archive_batch(indexed, archive_path, output)
    replay = puller.install_archive_batch(indexed, archive_path, output)

    assert result["new_receipt_count"] == 3
    assert result["receipt_ids"] == [row["receipt_id"] for row in indexed]
    assert replay["new_receipt_count"] == 0
    assert json.loads((output / "batch.json").read_text())["receipt_ids"] == []
    assert len(list((output / "receipts").glob("*.json"))) == 3


def test_first_index_publish_backfills_existing_immutable_receipts(
    tmp_path: Path,
) -> None:
    publish_root = tmp_path / "published"
    ready = tmp_path / "ready.json"
    for marker in ("a", "b"):
        value = receipt()
        value["receipt_id"] = marker * 64
        source = tmp_path / f"source-{marker}.json"
        source.write_text(json.dumps(value))
        publisher.publish(source, publish_root, ready)

    current = receipt()
    current["receipt_id"] = "c" * 64
    source = tmp_path / "source-c.json"
    source.write_text(json.dumps(current))
    index = tmp_path / "index.json"
    publisher.publish(source, publish_root, ready, index)

    payload = json.loads(index.read_text())
    assert payload["historical_backfill_complete"] is True
    assert {row["receipt_id"] for row in payload["entries"]} == {
        "a" * 64,
        "b" * 64,
        "c" * 64,
    }


def test_archive_batch_rejects_unexpected_member(tmp_path: Path) -> None:
    archive_path = tmp_path / "receipts.tar"
    with tarfile.open(archive_path, "w") as archive:
        member = tarfile.TarInfo("unexpected.json")
        member.size = 2
        archive.addfile(member, io.BytesIO(b"{}"))
    output = tmp_path / "output"
    output.mkdir()
    try:
        puller.install_archive_batch([], archive_path, output)
    except ValueError as exc:
        assert "unexpected" in str(exc)
    else:
        raise AssertionError("unexpected archive member must fail closed")


def test_publisher_rejects_unsafe_receipt(tmp_path: Path) -> None:
    value = receipt()
    value["safety"]["orders_sent"] = True
    source = tmp_path / "source.json"
    source.write_text(json.dumps(value))

    try:
        publisher.publish(source, tmp_path / "published", tmp_path / "ready.json")
    except ValueError as exc:
        assert "safety" in str(exc)
    else:
        raise AssertionError("unsafe receipt must be rejected")


def test_systemd_transport_is_targeted_and_keeps_one_bridge_writer() -> None:
    pull_timer = (ROOT / "deploy/systemd/weather-source-high-water-receipt-pull.timer").read_text()
    trigger_unit = (ROOT / "deploy/systemd/weather-source-high-water-receipt-trigger-v1.service").read_text()
    assert "OnUnitActiveSec=10s" in pull_timer
    assert "weather-station-max-jump-source-bridge-v1.service" in trigger_unit
    assert "weather-station-max-jump-atomic-v1.service" not in trigger_unit
    assert "weather-temperature-ladder-books.service" not in trigger_unit
    assert "--source-receipt-batch" in trigger_unit
    assert "--source-receipt-dir" in trigger_unit
    assert "orders" not in trigger_unit.lower()
    assert "telegram" not in trigger_unit.lower()
