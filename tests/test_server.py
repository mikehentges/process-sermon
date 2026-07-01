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
