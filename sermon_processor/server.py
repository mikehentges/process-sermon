"""Local Flask server: serves the UI and drives the pipeline. Single-user, one session."""
import subprocess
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


def choose_file():
    """Open the native macOS file dialog. Returns a POSIX path, or None if cancelled."""
    script = ('POSIX path of (choose file with prompt '
              '"Select the sermon recording")')
    result = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if result.returncode != 0:
        return None  # user cancelled
    return result.stdout.strip()


@app.post("/api/pick-file")
def pick_file():
    path = choose_file()
    if not path:
        return jsonify(cancelled=True)
    SESSION["input_path"] = path
    try:
        duration = pipeline.probe_duration(path)
    except pipeline.PipelineError as e:
        return jsonify(error=str(e)), 400
    return jsonify(name=Path(path).name, duration=duration)


@app.get("/api/video")
def video():
    if not SESSION["input_path"]:
        abort(404)
    return send_file(SESSION["input_path"], conditional=True)  # Range/seek support


@app.post("/api/set-params")
def set_params():
    data = request.get_json(force=True)
    for key in ("start_sec", "end_sec", "offset_ms", "title", "date_iso"):
        if key in data:
            SESSION[key] = data[key]
    return jsonify(ok=True)


def main():
    load_saved_config()
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    print(f"Sermon Processor running at http://127.0.0.1:{PORT}  (Ctrl-C to quit)")
    app.run(host="127.0.0.1", port=PORT, debug=False)


if __name__ == "__main__":
    main()
