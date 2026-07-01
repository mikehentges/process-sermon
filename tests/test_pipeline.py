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
