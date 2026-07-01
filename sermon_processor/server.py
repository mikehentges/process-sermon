"""Local Flask server: serves the UI and drives the pipeline. Single-user, one session."""
import threading
import webbrowser
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory, send_file, abort

from .config import CONFIG, load_saved_config
from . import pipeline

WEB_DIR = Path(__file__).parent / "web"
PORT = 8770

app = Flask(__name__, static_folder=str(WEB_DIR), static_url_path="")

SESSION = {
    "input_path": None, "start_sec": None, "end_sec": None,
    "offset_ms": 0, "title": "", "date_iso": None, "preview_path": None,
}


@app.route("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/api/health")
def health():
    return jsonify(ffmpeg=pipeline.ffmpeg_available())


def main():
    load_saved_config()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"Sermon Processor running at http://127.0.0.1:{PORT}  (Ctrl-C to quit)")
    app.run(host="127.0.0.1", port=PORT, debug=False)


if __name__ == "__main__":
    main()
