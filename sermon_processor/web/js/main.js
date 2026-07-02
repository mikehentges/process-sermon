import * as api from "./api.js";
import { fmt } from "./format.js";
import * as sync from "./sync.js";

const state = { fileLoaded: false, startSec: null, endSec: null };
const $ = (id) => document.getElementById(id);

// ffmpeg availability banner
api.health().then((h) => {
  if (!h.ffmpeg) {
    const w = $("ffmpegWarn");
    w.textContent = "⚠ ffmpeg not found — install with: brew install ffmpeg";
    w.classList.remove("hidden");
  }
});

// Default date to today (browser-local).
const _today = new Date();
$("date").value = `${_today.getFullYear()}-${String(_today.getMonth() + 1).padStart(2, "0")}-${String(_today.getDate()).padStart(2, "0")}`;

function updateProcessEnabled() {
  $("processBtn").disabled = !(
    state.fileLoaded && state.startSec != null && state.endSec != null &&
    state.endSec > state.startSec && $("title").value.trim()
  );
}
$("title").addEventListener("input", updateProcessEnabled);

// 1 · Pick
$("pickBtn").addEventListener("click", async () => {
  const res = await api.pickFile();
  if (res.cancelled) return;
  if (res.error) { alert(res.error); return; }
  state.fileLoaded = true;
  $("fileName").textContent = res.name;
  state.startSec = null;
  state.endSec = null;
  $("startLabel").textContent = "—";
  $("endLabel").textContent = "—";
  $("reviewStep").classList.add("hidden");
  const v = $("video");
  v.src = "/api/video?ts=" + Date.now();
  v.load();
  updateProcessEnabled();
});

// 2 · Start / stop
const video = $("video");
$("setStart").addEventListener("click", () => {
  state.startSec = video.currentTime;
  $("startLabel").textContent = fmt(state.startSec);
  updateProcessEnabled();
});
$("setEnd").addEventListener("click", () => {
  state.endSec = video.currentTime;
  $("endLabel").textContent = fmt(state.endSec);
  updateProcessEnabled();
});
$("back").addEventListener("click", () => { video.currentTime = Math.max(0, video.currentTime - 1 / 30); });
$("fwd").addEventListener("click", () => { video.currentTime += 1 / 30; });

// 3 · Sync (implemented in sync.js; wired in Task 14)
$("loadSync").addEventListener("click", async () => {
  const res = await api.loadSyncClip(video.currentTime);
  if (res.error) { alert(res.error); return; }
  $("syncArea").classList.remove("hidden");
  const sv = $("syncVideo");
  sv.src = res.url + "?ts=" + Date.now();
  await sync.initSync(sv.src, sv, $("syncSlider"), $("syncReadout"), $("syncReset"));
});

// 5 · Process
$("processBtn").addEventListener("click", async () => {
  await api.setParams({
    start_sec: state.startSec,
    end_sec: state.endSec,
    offset_ms: sync.getOffsetMs(),
    title: $("title").value.trim(),
    date_iso: $("date").value,
  });
  $("processBtn").disabled = true;
  $("progress").textContent = "Starting…";
  await api.startProcess();
  pollProgress();
});

function pollProgress() {
  const timer = setInterval(async () => {
    const st = await api.getProgress();
    if (st.error) {
      clearInterval(timer);
      $("progress").textContent = "Error: " + st.error;
      $("processBtn").disabled = false;
      return;
    }
    $("progress").textContent = st.stage;
    if (st.done) {
      clearInterval(timer);
      $("progress").textContent = "Done — review below.";
      const rv = $("reviewVideo");
      rv.src = "/api/preview?ts=" + Date.now();
      rv.load();
      $("reviewStep").classList.remove("hidden");
      $("reviewStep").scrollIntoView({ behavior: "smooth" });
    }
  }, 1000);
}

// 6 · Finalize
$("finalizeBtn").addEventListener("click", async () => {
  $("finalizeBtn").disabled = true;
  const res = await api.finalize($("copyNetwork").checked);
  if (res.error) {
    $("finalResult").textContent = "Error: " + res.error;
    $("finalizeBtn").disabled = false;
    return;
  }
  const net = res.network_copied ? "copied to network" : "not copied to network";
  $("finalResult").textContent = `✓ Saved: ${res.local_path} (${net})`;
});

export { state, updateProcessEnabled };
