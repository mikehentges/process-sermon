# Sermon Processor

Automates the weekly sermon video workflow:
**Raw recording → Trim → Sync fix → Title card → Final MP4 → Network share**

---

## Prerequisites

Run the installer once (requires internet connection):

```bash
bash install.sh
```

This installs Homebrew, FFmpeg, and uv if not already present, then installs the
`process-sermon` command to `~/.local/bin`.

The installer puts the `process-sermon` command in `~/.local/bin` and adds that
folder to your PATH. If `process-sermon` isn't found right after install, open a
new terminal window (or run `source ~/.zprofile`).

> **Running from the repo without installing (development):**
> `uv run process_sermon.py recording.mov --start ... --end ... --title "..."`
> uv provisions Pillow automatically from the script's inline metadata.

---

## Installing on another Mac

The install is self-contained and works on both Intel and Apple Silicon Macs.
On a machine that does **not** have this folder synced:

1. Get the repo onto the machine — `git clone` it, or copy the folder via
   AirDrop / USB.
2. From inside the folder, run `bash install.sh`.
3. Copy your title card graphic to `~/SermonAssets/title_card_background.jpg`.

`install.sh` installs Homebrew, FFmpeg, and uv as needed, then installs the
`process-sermon` command. It's safe to re-run any time to update the command.

---

## One-Time Configuration

Open `process_sermon.py` in any text editor. Near the top is a `CONFIG` block — 
update these values for your setup:

| Setting | What it controls |
|---|---|
| `title_graphic` | Path to your PNG background image for the title card |
| `network_output_dir` | Mount point of your network share (see below) |
| `local_output_dir` | Where finished files are saved locally (default: ~/Desktop/Sermons) |
| `font_path` | Font used for title card text |
| `title_y_pos` | Vertical position of sermon title (0.0 = top, 1.0 = bottom) |
| `date_y_pos` | Vertical position of date line |
| `title_font_size` | Font size for sermon title (pixels) |
| `date_font_size` | Font size for date |
| `output_crf` | Video quality (18 = high, 22 = good, 28 = smaller file) |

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

### 1. Find your timestamps

Open the raw recording in **QuickTime Player**.  
Click the timeline to scrub — the current time displays at the bottom as `HH:MM:SS`.

Note:
- **Start time** — just after the opening prayer ends, when the sermon begins
- **End time** — just before the closing prayer begins

**VLC** is useful if you need more precision — it shows milliseconds and lets you 
step frame-by-frame with the `E` key.

### 2. Run the script

```bash
process-sermon /path/to/recording.mov \
    --start 00:18:34 \
    --end 00:47:12 \
    --title "Your Sermon Title Here"
```

That's it. The script handles everything else automatically.

### 3. Output

- Final MP4 saved to `~/Desktop/Sermons/YYYY-MM-DD_Sermon_Title.mp4`
- Copied to `\\hc_share\public\sermon_recordings` (if share is mounted)

---

## What the Script Does

```
[1/5] Detect audio offset    — reads stream timestamps from the recording
[2/5] Trim to sermon window  — fast stream copy, no re-encode
[3/5] Apply sync correction  — shifts audio track by detected offset
[4/5] Render title card      — 4-second clip: your graphic + title + date
[5/5] Assemble final video   — title card + corrected sermon → MP4
 [+]  Copy to network drive
```

**Estimated runtime on Intel MacBook Pro:** ~4–6 minutes for a 25-min sermon.

---

## All Command-Line Options

```
process-sermon <input_file> --start HH:MM:SS --end HH:MM:SS --title "Title"

Required:
  input             Path to the raw recording file (.mov, .mp4, etc.)
  --start           Sermon start timestamp (HH:MM:SS)
  --end             Sermon end timestamp (HH:MM:SS)
  --title           Sermon title — use quotes if it contains spaces

Optional:
  --offset <ms>     Audio offset in milliseconds, overrides auto-detection
                    Positive = delay audio, Negative = advance audio
  --no-auto-offset  Skip auto-detection, use stored offset value only
  --skip-network    Don't copy to network drive
  --keep-temp       Keep intermediate files in /tmp/sermon_processor (for debugging)
```

---

## Audio Sync

The script automatically detects the audio/video offset by reading the stream 
start times embedded in the recording file. It saves the detected value so it 
can be reused if detection doesn't find anything new.

**If the auto-detected offset is wrong**, you can override it:

```bash
# Delay audio by 320 milliseconds
process-sermon recording.mov --start ... --end ... --title "..." --offset 320

# Advance audio by 200 milliseconds  
process-sermon recording.mov --start ... --end ... --title "..." --offset -200
```

The corrected value is saved automatically for future runs.

**To check what offset is currently stored:**
```bash
cat ~/.sermon_processor.json
```

---

## Title Card Text Position

After your first test run, check whether the text lands in the right spot 
on your graphic. Adjust `title_y_pos` and `date_y_pos` in CONFIG:

- `0.5` = vertical center of the frame
- `0.72` = 72% down from the top (default — lower third area)
- `0.85` = near the bottom

Re-run with `--skip-network` until the positioning looks right, then you're done.

---

## Troubleshooting

**"FFmpeg not found"**  
→ Run `bash install.sh` or manually: `brew install ffmpeg`

**"Title graphic not found"**  
→ Copy your image to `~/SermonAssets/title_card_background.jpg`  
   or update `title_graphic` in CONFIG to the correct path

**Network share not reachable**  
→ Mount it first: Finder > Go > Connect to Server > `smb://hc_share/public`  
→ The script will warn and skip the copy rather than fail

**Title card text is misaligned**  
→ Adjust `title_y_pos` and `date_y_pos` in CONFIG (values between 0.0–1.0)

**Audio still out of sync after processing**  
→ Run with `--keep-temp`, play back `/tmp/sermon_processor/02_synced.mp4`  
   to isolate whether the issue is in the sync step or elsewhere  
→ Then override manually: `--offset 250` (adjust value until it's right)
