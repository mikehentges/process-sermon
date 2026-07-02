import subprocess
from pathlib import Path

import pytest

from sermon_processor import pipeline
from tests.conftest import (
    format_duration, audio_duration, stream_start_time, resolution, has_audio, mean_volume_db,
)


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


def test_offset_zero_copies(clip, tmp_path):
    out = tmp_path / "same.mp4"
    pipeline.apply_audio_offset(clip, 0, out)
    assert out.read_bytes() == clip.read_bytes()


def test_positive_offset_delays_audio(clip, tmp_path):
    out = tmp_path / "delayed.mp4"
    before = audio_duration(clip)
    pipeline.apply_audio_offset(clip, 500, out)
    assert audio_duration(out) - before > 0.3  # ~0.5s of leading silence added


def test_negative_offset_produces_valid_output(clip, tmp_path):
    out = tmp_path / "advanced.mp4"
    pipeline.apply_audio_offset(clip, -120, out)
    assert out.exists()
    assert abs(format_duration(out) - format_duration(clip)) < 0.5
    # A negative offset must ADVANCE audio relative to video, i.e. video is
    # delayed. So the video stream's start_time must be later than audio's.
    v_start = stream_start_time(out, "v:0")
    a_start = stream_start_time(out, "a:0")
    assert v_start > a_start, (
        f"expected video delayed relative to audio (v:0 > a:0), "
        f"got v:0={v_start} a:0={a_start}"
    )


def test_title_card_matches_source_resolution(clip, tmp_path, monkeypatch):
    from PIL import Image
    from sermon_processor.config import CONFIG

    # Graphic is deliberately a DIFFERENT size than the source clip (320x240)
    # so this test actually exercises the resize-to-source-resolution behavior
    # instead of passing coincidentally because both happened to match.
    oversized_graphic = tmp_path / "oversized_title.png"
    Image.new("RGB", (640, 480), (20, 40, 80)).save(oversized_graphic)
    monkeypatch.setitem(CONFIG, "title_graphic", str(oversized_graphic))

    out = tmp_path / "card.mp4"
    pipeline.build_title_card("Test Title", "June 30, 2026", out, clip)
    assert out.exists()
    assert resolution(out) == resolution(clip)   # (320, 240), NOT the graphic's (640, 480)
    assert abs(format_duration(out) - 4.0) < 0.3
    assert has_audio(out) is False               # -an: silent card


def test_title_card_missing_graphic_raises(clip, tmp_path, monkeypatch):
    from sermon_processor.config import CONFIG
    monkeypatch.setitem(CONFIG, "title_graphic", str(tmp_path / "nope.jpg"))
    with pytest.raises(pipeline.PipelineError, match="Title graphic not found"):
        pipeline.build_title_card("T", "D", tmp_path / "card.mp4", clip)


def test_concatenate_lengths_add(clip, tmp_path):
    card = tmp_path / "card.mp4"
    pipeline.build_title_card("T", "D", card, clip)          # ~4s, silent
    body = tmp_path / "body.mp4"
    pipeline.trim_video(clip, 0.0, 3.0, body)                # ~3s
    out = tmp_path / "final.mp4"
    pipeline.concatenate_videos(card, body, out)
    assert out.exists()
    assert has_audio(out) is True
    assert abs(format_duration(out) - 7.0) < 0.6             # 4 + 3


def test_copy_to_network_skips_when_absent(clip, tmp_path, monkeypatch):
    from sermon_processor.config import CONFIG
    monkeypatch.setitem(CONFIG, "network_output_dir", str(tmp_path / "no_such_share"))
    assert pipeline.copy_to_network(clip) is False


def test_copy_to_network_copies_when_present(clip, tmp_path):
    from sermon_processor.config import CONFIG
    Path(CONFIG["network_output_dir"]).mkdir(parents=True, exist_ok=True)
    assert pipeline.copy_to_network(clip) is True
    assert (Path(CONFIG["network_output_dir"]) / clip.name).exists()


def _job(clip):
    return pipeline.SermonJob(input_path=clip, start_sec=0.0, end_sec=3.0,
                              offset_ms=0, title="Grace & Peace", date_iso="2026-06-30")


def test_display_date_and_filename(clip):
    job = _job(clip)
    assert pipeline.display_date("2026-06-30") == "June 30, 2026"
    assert pipeline.output_filename(job) == "2026-06-30_Grace_&_Peace.mp4"


def test_output_filename_strips_quotes(clip):
    job = pipeline.SermonJob(input_path=clip, start_sec=0.0, end_sec=3.0,
                             offset_ms=0, title='Elder\'s "Q&A"', date_iso="2026-06-30")
    assert pipeline.output_filename(job) == "2026-06-30_Elders_Q&A.mp4"


def test_output_filename_sanitizes_slash_and_colon(clip):
    # "/" would otherwise turn into a subdirectory separator on save.
    job = pipeline.SermonJob(input_path=clip, start_sec=0.0, end_sec=3.0,
                             offset_ms=0, title="Law/Gospel: Part 1", date_iso="2026-06-30")
    name = pipeline.output_filename(job)
    assert "/" not in name
    assert ":" not in name
    assert name == "2026-06-30_Law-Gospel-_Part_1.mp4"


def test_process_produces_preview(clip):
    preview = pipeline.process(_job(clip))
    assert preview.exists()
    assert abs(format_duration(preview) - 7.0) < 0.8   # 4s card + 3s body


def test_process_routes_synced_file_not_trimmed(clip):
    """Regression guard for stage-routing bugs: with offset_ms=0 (the only
    other process() test's value), synced == trimmed byte-for-byte, so a bug
    that concatenates the trimmed file instead of the synced one would be
    undetectable. A non-zero offset makes concatenate_videos's re-encode
    produce a byte-identical final container *duration* regardless of which
    file it was given (verified empirically — the concat step's video stream
    dictates the reported duration, so it cannot distinguish the two), so
    instead we measure audio content: adelay=500 prepends 500ms of silence to
    the sermon segment's audio, so the window just after the 4s title card
    (t=4.05..4.15) is near-silent (~-91 dB) under correct routing but carries
    the 440Hz test tone (~-24 dB) under buggy routing.
    """
    job = pipeline.SermonJob(input_path=clip, start_sec=0.0, end_sec=3.0,
                             offset_ms=500, title="Grace & Peace", date_iso="2026-06-30")
    preview = pipeline.process(job)
    assert preview.exists()
    # Measured: ~-91 dB (silence) for correct routing (synced file, with its
    # adelay-prepended silence, concatenated) vs ~-24 dB (tone) for buggy
    # routing (trimmed file, with no leading silence, concatenated instead).
    # -50 dB sits comfortably between the two with wide margin either way.
    volume = mean_volume_db(preview, start=4.05, duration=0.10)
    assert volume < -50, (
        f"expected near-silence just after the title card (synced file's "
        f"adelay-prepended 500ms should land here), got {volume} dB — "
        f"suggests concatenate_videos received the trimmed file instead of "
        f"the synced one"
    )


def test_finalize_writes_local_and_reports_network(clip):
    from sermon_processor.config import CONFIG
    preview = pipeline.process(_job(clip))
    result = pipeline.finalize(preview, _job(clip), copy_network=False)
    assert Path(result["local_path"]).exists()
    assert result["local_path"].endswith("2026-06-30_Grace_&_Peace.mp4")
    assert result["network_copied"] is False


def test_cli_end_to_end(clip, tmp_path, capsys):
    from sermon_processor.config import CONFIG
    from sermon_processor import cli
    cli.main([str(clip), "--start", "0", "--end", "3",
              "--title", "CLI Test", "--date", "2026-06-30", "--skip-network"])
    out = Path(CONFIG["local_output_dir"]) / "2026-06-30_CLI_Test.mp4"
    assert out.exists()
    assert "Done" in capsys.readouterr().out


def test_cli_bad_timestamp_friendly_error(clip, capsys):
    from sermon_processor import cli
    with pytest.raises(SystemExit) as exc:
        cli.main([str(clip), "--start", "abc", "--end", "3",
                  "--title", "X", "--skip-network"])
    assert exc.value.code == 1
    assert "ERROR" in capsys.readouterr().out


def test_cli_bad_date_friendly_error(clip, capsys):
    from sermon_processor import cli
    with pytest.raises(SystemExit) as exc:
        cli.main([str(clip), "--start", "0", "--end", "3",
                  "--title", "X", "--date", "06/30/2026", "--skip-network"])
    assert exc.value.code == 1
    assert "ERROR" in capsys.readouterr().out


def test_extract_clip(clip, tmp_path):
    out = tmp_path / "sync.mp4"
    pipeline.extract_clip(clip, center_sec=3.0, window_sec=2.0, output_path=out)
    assert out.exists()
    assert abs(format_duration(out) - 2.0) < 0.4
    assert has_audio(out) is True  # carrying audio is the clip's entire purpose
