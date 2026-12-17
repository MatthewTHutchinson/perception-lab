"""Check the boundaries that keep replay honest: time, frames and input isolation."""

import json
from pathlib import Path
import numpy as np
import pytest
from PIL import Image
from perception_lab.desktop import store, jobs


def recording(root):
    root.mkdir(exist_ok=True)
    Image.new("RGB", (8, 6)).save(root / "image.png")
    (root / "manifest.json").write_text('{"schema":1}')
    T = np.eye(4)
    T[:3, 3] = [10, 0, 0]
    rows = [
        dict(
            t=t,
            image="image.png",
            world_from_camera=T.tolist(),
            raw_position=[12, 1, 0],
        )
        for t in [1.0, 1.1]
    ]
    (root / "frames.jsonl").write_text("\n".join(map(json.dumps, rows)))
    return rows


def test_relative_position_removes_phone_translation(tmp_path):
    recording(tmp_path)
    record = store.load_recording(tmp_path)
    result = store.timeline(record)
    assert result[0]["relative"] == [2, 1, 0]
    assert result[0]["object"] == [12, 1, 0]
    assert result[1]["time"] == pytest.approx(0.1)


def test_relative_position_rotates_into_camera_axes(tmp_path):
    rows = recording(tmp_path)
    rows[0]["world_from_camera"] = [
        [0, -1, 0, 10],
        [1, 0, 0, 0],
        [0, 0, 1, 0],
        [0, 0, 0, 1],
    ]
    result = store.timeline({"frames": rows})
    assert result[0]["relative"] == [1, -2, 0]


def test_recording_rejects_duplicate_time(tmp_path):
    rows = recording(tmp_path)
    rows[1]["t"] = rows[0]["t"]
    (tmp_path / "frames.jsonl").write_text("\n".join(map(json.dumps, rows)))
    with pytest.raises(ValueError, match="increasing"):
        store.load_recording(tmp_path)


def test_file_escape_including_symlinks_is_rejected(tmp_path):
    root = tmp_path / "run"
    root.mkdir()
    (root / "outside").symlink_to(tmp_path / "private")
    for path in ["../private", "outside"]:
        with pytest.raises(ValueError, match="leaves"):
            store.safe_child(root, path)


def test_phone_replay_requires_calibration_before_export(tmp_path, monkeypatch):
    recording(tmp_path)
    record = store.load_recording(tmp_path)
    monkeypatch.setattr(jobs, "BINARY", Path(__file__))
    with pytest.raises(ValueError, match="calibration is required"):
        jobs.prepare_openvins(record, {"start": 0, "stop": 2}, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_worker_results_preserve_original_frame_index(tmp_path):
    worker = object.__new__(jobs.Jobs)
    worker.root = tmp_path
    worker.records = {"test": {"kind": "openvins", "request": {"start": 20}}}
    folder = tmp_path / "test/visual"
    folder.mkdir(parents=True)
    (folder / "frames.jsonl").write_text(
        '{"t":1,"image":"0.jpg"}\n{"t":2,"image":"1.jpg"}\n{"t":'
    )
    assert [r["index"] for r in worker.results("test")["frames"]] == [20, 21]


def test_host_and_cross_origin_rejection():
    from fastapi.testclient import TestClient
    from perception_lab.desktop.server import app

    client = TestClient(app)
    assert (
        client.post(
            "/api/refresh", json={}, headers={"Origin": "https://unrelated.example"}
        ).status_code
        == 403
    )
    assert (
        client.get("/api/library", headers={"Host": "unrelated.example"}).status_code
        == 403
    )
    assert client.post("/api/refresh", content="{}").status_code == 415
    assert client.get("/api/library").status_code == 200
