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
