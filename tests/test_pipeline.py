import subprocess
import pytest

from sermon_processor import pipeline
from tests.conftest import format_duration


def test_timestamp_to_seconds():
    assert pipeline.timestamp_to_seconds("00:01:30") == 90
    assert pipeline.timestamp_to_seconds("01:30") == 90
    assert pipeline.timestamp_to_seconds("90") == 90


def test_ffmpeg_available():
    assert pipeline.ffmpeg_available() is True


def test_probe_helpers(clip):
    assert pipeline.probe_resolution(clip) == (320, 240)
    assert abs(pipeline.probe_duration(clip) - 6.0) < 0.3


def test_run_cmd_raises_pipeline_error_on_failure():
    with pytest.raises(pipeline.PipelineError):
        pipeline.run_cmd(["ffmpeg", "-nonsense-flag"], "bad command")


def test_probe_resolution_no_video_raises(tmp_path):
    audio = tmp_path / "audio_only.m4a"
    subprocess.run([
        "ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:a", "aac", str(audio),
    ], check=True, capture_output=True)
    with pytest.raises(pipeline.PipelineError):
        pipeline.probe_resolution(audio)


def test_trim_video_duration(clip, tmp_path):
    out = tmp_path / "trimmed.mp4"
    pipeline.trim_video(clip, 1.0, 4.0, out)
    assert out.exists()
    assert abs(format_duration(out) - 3.0) < 0.3
