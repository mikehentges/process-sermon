import time
from pathlib import Path

import pytest


@pytest.fixture
def client():
    from sermon_processor.server import app, SESSION
    SESSION.update(input_path=None, start_sec=None, end_sec=None,
                   offset_ms=0, title="", date_iso=None, preview_path=None)
    app.config.update(TESTING=True)
    return app.test_client()


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.get_json()["ffmpeg"] is True


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"Sermon" in r.data


def test_pick_file_sets_session(client, clip, monkeypatch):
    import sermon_processor.server as srv
    monkeypatch.setattr(srv, "choose_file", lambda: str(clip))
    r = client.post("/api/pick-file")
    body = r.get_json()
    assert body["name"] == clip.name
    assert body["duration"] > 0
    assert srv.SESSION["input_path"] == str(clip)


def test_pick_file_cancelled(client, monkeypatch):
    import sermon_processor.server as srv
    monkeypatch.setattr(srv, "choose_file", lambda: None)
    assert client.post("/api/pick-file").get_json()["cancelled"] is True


def test_set_params_updates_session(client):
    import sermon_processor.server as srv
    r = client.post("/api/set-params", json={
        "start_sec": 5.0, "end_sec": 100.0, "offset_ms": -40,
        "title": "Hope", "date_iso": "2026-06-30"})
    assert r.get_json()["ok"] is True
    assert srv.SESSION["end_sec"] == 100.0
    assert srv.SESSION["title"] == "Hope"


def test_video_requires_file(client):
    assert client.get("/api/video").status_code == 404


def test_process_runs_in_background(client, clip, monkeypatch):
    import sermon_processor.server as srv
    srv.SESSION.update(input_path=str(clip), start_sec=0.0, end_sec=3.0,
                       offset_ms=0, title="BG", date_iso="2026-06-30")

    def fake_process(job, cb=None):
        if cb: cb("Trimming")
        out = Path(srv.CONFIG["temp_dir"]); out.mkdir(parents=True, exist_ok=True)
        p = out / "preview.mp4"; p.write_bytes(b"fake"); return p
    monkeypatch.setattr(srv.pipeline, "process", fake_process)

    assert client.post("/api/process").get_json()["ok"] is True
    for _ in range(50):
        st = client.get("/api/progress").get_json()
        if st["done"] or st["error"]:
            break
        time.sleep(0.05)
    assert st["done"] is True
    assert srv.SESSION["preview_path"].endswith("preview.mp4")


def test_process_rejects_end_not_after_start(client, clip):
    import sermon_processor.server as srv
    srv.SESSION.update(input_path=str(clip), start_sec=10.0, end_sec=5.0,
                       offset_ms=0, title="Bad", date_iso="2026-06-30")
    r = client.post("/api/process")
    assert r.status_code == 400
    assert "End time must be after start time" in r.get_json()["error"]


def test_finalize_copies_preview(client, clip, monkeypatch):
    import sermon_processor.server as srv
    preview = Path(srv.CONFIG["temp_dir"]); preview.mkdir(parents=True, exist_ok=True)
    pv = preview / "preview.mp4"; pv.write_bytes(clip.read_bytes())
    srv.SESSION.update(preview_path=str(pv), start_sec=0.0, end_sec=3.0,
                       offset_ms=0, title="Fin", date_iso="2026-06-30", input_path=str(clip))
    r = client.post("/api/finalize", json={"copy_network": False})
    body = r.get_json()
    assert body["network_copied"] is False
    assert Path(body["local_path"]).exists()


def test_sync_clip_endpoint(client, clip, monkeypatch):
    import sermon_processor.server as srv
    srv.SESSION["input_path"] = str(clip)
    r = client.post("/api/sync-clip", json={"center_sec": 3.0, "window_sec": 2.0})
    assert "url" in r.get_json()
    assert client.get("/api/sync-clip-media").status_code == 200
