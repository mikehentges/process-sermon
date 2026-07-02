# Sermon Processor

Automates the weekly sermon video workflow:
**Raw recording → Trim → Sync fix → Title card → Final MP4 → Network share**

A local web app walks you through picking the recording, marking the sermon
window, and dialing in audio sync by ear/eye — then processes, lets you
review the result, and saves it (with an optional network copy). A headless
CLI is also available for re-running a job without the browser.

---

## Prerequisites

Run the installer once (requires internet connection):

```bash
bash install.sh
```

This installs Homebrew, FFmpeg, and uv if not already present, installs the
`process-sermon` CLI shim to `~/.local/bin`, adds a double-click "Sermon
Processor" launcher to your Desktop, and primes the Python environment
(`uv sync`).

The installer puts the `process-sermon` command in `~/.local/bin` and adds that
folder to your PATH. If `process-sermon` isn't found right after install, open a
new terminal window (or run `source ~/.zprofile`).

> **Running from the repo without installing (development):**
> `uv run python -m sermon_processor.server` launches the web app;
> `uv run python -m sermon_processor.cli recording.mov --start ... --end ... --title "..."`
> runs the headless CLI. uv provisions Flask/Pillow automatically from
> `pyproject.toml`.

---

## Installing on another Mac

The install is self-contained and works on both Intel and Apple Silicon Macs.
On a machine that does **not** have this folder synced:

1. Get the repo onto the machine — `git clone` it, or copy the folder via
   AirDrop / USB.
2. From inside the folder, run `bash install.sh`.
3. Copy your title card graphic to `~/SermonAssets/title_card_background.jpg`.

`install.sh` installs Homebrew, FFmpeg, and uv as needed, then installs the
`process-sermon` CLI shim and the Desktop launcher. It's safe to re-run any
time to update them.

---

## One-Time Configuration

Open `sermon_processor/config.py` in any text editor. Near the top is a
`CONFIG` dict — update these values for your setup:

| Setting | What it controls |
|---|---|
| `title_graphic` | Path to your PNG/JPG background image for the title card |
| `network_output_dir` | Mount point of your network share (see below) |
| `local_output_dir` | Where finished files are saved locally (default: ~/Desktop/Sermons) |
| `font_path` | Font used for title card text |
| `title_y_pos` | Vertical position of sermon title (0.0 = top, 1.0 = bottom) |
| `date_y_pos` | Vertical position of date line |
| `title_font_size` | Font size for sermon title (pixels) |
| `date_font_size` | Font size for date |
| `output_crf` | Video quality (18 = high, 22 = good, 28 = smaller file) |

> A settings change learned or saved at runtime is stored in
> `~/.sermon_processor.json`, which is merged **over** these defaults on
> every run — see the Troubleshooting section below if an edit here doesn't
> seem to take effect.

### Finding your font path

```bash
fc-list | grep -i helvetica
```

### Mounting the network share

1. In Finder, go to **Go > Connect to Server**
2. Enter: `smb://hc_share/public`
3. Once connected, it mounts at `/Volumes/public`
4. Confirm `network_output_dir` in CONFIG is `/Volumes/public/sermon_recordings`

To make the share mount automatically at login:
**System Settings > General > Login Items** → add the mounted volume.

---

## Weekly Workflow

### 1. Launch the app

Double-click **"Sermon Processor"** on your Desktop. It opens a browser tab
at `http://127.0.0.1:8770`. (Or run `uv run python -m sermon_processor.server`
from the project folder.)

### 2. Pick the recording

Click **Choose recording…** — this opens the normal macOS file picker.

### 3. Mark start & stop

Scrub the video (use the frame-step buttons for precision), then click
**Set start** just after the opening prayer ends and **Set end** just before
the closing prayer begins.

### 4. Dial in audio sync

Park the video on a clear talking moment and click **Load sync clip**. Drag
the offset slider until the lips and audio line up, then move on — there's
no auto-detection anymore, this manual lip-match replaces it.

### 5. Fill in the title & date, then process

Enter the sermon title and confirm the date, click **Process**, and watch the
progress readout. When it finishes, the review step shows the finished
preview so you can check it before saving.

### 6. Review & finalize

Watch the preview. Check **Copy to network share** if you want the network
copy too, then click **Approve & finalize** to save the final file locally
(and to the network, if checked).

### Headless re-run (no browser)

```bash
process-sermon /path/to/recording.mov \
    --start 00:18:34 \
    --end 00:47:12 \
    --title "Your Sermon Title Here" \
    --offset 0
```

This is the same pipeline the app uses, useful for scripting or re-running a
job with a known-good offset without opening the browser.

### Output

- Final MP4 saved to `~/Desktop/Sermons/YYYY-MM-DD_Sermon_Title.mp4`
- Copied to `\\hc_share\public\sermon_recordings` (if share is mounted and
  the network-copy option was used)

---

## What the App Does

```
[1/4] Trim to sermon window  — accurate re-encoded trim (matches A/V cut point)
[2/4] Apply sync correction  — shifts audio track by the offset you dialed in
[3/4] Render title card      — 4-second clip: your graphic + title + date
[4/4] Assemble final video   — title card + corrected sermon → MP4
 [+]  Copy to network drive (optional)
```

**Estimated runtime on Intel MacBook Pro:** ~4–6 minutes for a 25-min sermon.

---

## Headless CLI Options

```
process-sermon <input_file> --start HH:MM:SS --end HH:MM:SS --title "Title"

Required:
  input             Path to the raw recording file (.mov, .mp4, etc.)
  --start           Sermon start timestamp (HH:MM:SS)
  --end             Sermon end timestamp (HH:MM:SS)
  --title           Sermon title — use quotes if it contains spaces

Optional:
  --offset <ms>     Audio offset in milliseconds (default 0)
                    Positive = delay audio, Negative = advance audio
  --date            Output date, YYYY-MM-DD (default: today)
  --skip-network    Don't copy to network drive
```

---

## Audio Sync

There is no automatic offset detection — audio sync is dialed in by ear/eye
each time, either in the app's **Sync (lip-match)** step (drag the slider
while the sync clip loops, watching for lips matching the audio) or via the
CLI's `--offset` flag. Drag the slider positive (delay) if the sound arrives
BEFORE the lips move, and negative (advance) if the sound arrives AFTER the
lips move:

```bash
# Delay audio by 320 milliseconds
process-sermon recording.mov --start ... --end ... --title "..." --offset 320

# Advance audio by 200 milliseconds
process-sermon recording.mov --start ... --end ... --title "..." --offset -200
```

The offset is **not** saved between runs — it's specific to each recording,
so you always dial it in fresh.

---

## Title Card Text Position

After your first test run, check whether the text lands in the right spot
on your graphic. Adjust `title_y_pos` and `date_y_pos` in
`sermon_processor/config.py` (or in `~/.sermon_processor.json`, which
overrides it):

- `0.3` = 30% down from the top (shipped default for `title_y_pos`)
- `0.35` = 35% down from the top (shipped default for `date_y_pos`)
- `0.5` = vertical center of the frame
- `0.85` = near the bottom

Re-run with `--skip-network` (CLI) or leave "Copy to network share"
unchecked (app) until the positioning looks right, then you're done.

---

## Troubleshooting

**"FFmpeg not found"**
→ Run `bash install.sh` or manually: `brew install ffmpeg`

**"Title graphic not found"**
→ Copy your image to `~/SermonAssets/title_card_background.jpg`
   or update `title_graphic` in `sermon_processor/config.py` (or
   `~/.sermon_processor.json`) to the correct path

**Network share not reachable**
→ Mount it first: Finder > Go > Connect to Server > `smb://hc_share/public`
→ The app will warn and skip the copy rather than fail

**Title card text is misaligned**
→ Adjust `title_y_pos` and `date_y_pos` in `sermon_processor/config.py`
   (values between 0.0–1.0)

**A config edit doesn't seem to take effect**
→ Check `~/.sermon_processor.json` — if the key is set there, it overrides
   `sermon_processor/config.py`. Edit it directly, or delete the file to
   fall back to the in-file defaults.

**Audio still out of sync after processing**
→ Intermediate files are left in `/tmp/sermon_processor/` (e.g.
   `02_synced.mp4`) — play them back to isolate whether the issue is in the
   sync step or elsewhere
→ Then re-run with a corrected `--offset` (CLI) or re-dial the slider in the
   app's sync step

**Audio goes silent after the sync clip loops**
→ The sync tool re-locks audio when the looping video wraps, relying on
   browser behavior that varies. The app has been validated in the browser it
   normally opens in. If you've switched default browsers and hit this, switch
   back for the sync step — the rest of the app is unaffected.

**The Desktop "Sermon Processor" launcher stops working (window flashes an
error and closes)**
→ The launcher has the project folder's path baked in, so this usually means
   the folder was moved or renamed. Re-run `bash install.sh` from the
   project folder's new location to regenerate the launcher.
