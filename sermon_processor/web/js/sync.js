// sermon_processor/web/js/sync.js — live Web Audio lip-sync tool (Task 14)
//
// Mechanism: the muted <video> is the master clock — it plays natively and
// smoothly. The sync clip's audio is decoded once into an AudioBuffer and
// played through a BufferSource. Whenever the audio's playback position
// drifts more than 30ms from `video.currentTime + offset` (including at each
// loop wrap), the source is stopped and a fresh one is started at the
// corrected position. Small offsets (<150ms) make the approximate lock
// imperceptible to the operator dialing in sync.

let ctx = null, buffer = null, source = null;
let video = null, sliderEl = null, readoutEl = null, resetBtn = null;
let offsetSec = 0, running = false, rafId = null, srcStart = 0, srcPos = 0;

export async function initSync(clipUrl, videoEl, sliderElArg, readoutElArg, resetBtnArg) {
  teardown();
  video = videoEl;
  sliderEl = sliderElArg;
  readoutEl = readoutElArg;
  resetBtn = resetBtnArg;

  ctx = new (window.AudioContext || window.webkitAudioContext)();
  const arr = await (await fetch(clipUrl)).arrayBuffer();
  buffer = await ctx.decodeAudioData(arr);

  // Named, module-level handlers (not per-call closures) so teardown() can
  // remove exactly what initSync() added. "Load sync clip" reuses the same
  // #syncVideo/#syncSlider/#syncReset DOM nodes across repeated clicks, and
  // teardown() is called at the top of every initSync(), so this keeps
  // listener count stable at one-each instead of stacking a new set per load.
  video.addEventListener("play", start);
  video.addEventListener("pause", stop);
  video.addEventListener("seeking", onSeeking);
  sliderEl.addEventListener("input", applySlider);
  resetBtn.addEventListener("click", onReset);

  applySlider();
}

function applySlider() {
  const v = Number(sliderEl.value);
  offsetSec = v / 1000;
  readoutEl.textContent = `${v >= 0 ? "+" : ""}${v} ms`;
}

function onReset() {
  sliderEl.value = 0;
  applySlider();
}

function onSeeking() {
  if (running) resyncNow();
}

function wrap(pos) {
  return ((pos % buffer.duration) + buffer.duration) % buffer.duration;
}

function startSource(atPos) {
  if (source) { try { source.stop(); } catch (e) {} }
  source = ctx.createBufferSource();
  source.buffer = buffer;
  source.connect(ctx.destination);
  const pos = wrap(atPos);
  source.start(0, pos);
  srcStart = ctx.currentTime;
  srcPos = pos;
}

const desiredPos = () => video.currentTime + offsetSec;
const currentPos = () => srcPos + (ctx.currentTime - srcStart);

function resyncNow() {
  if (buffer) startSource(desiredPos());
}

function start() {
  if (running) return;
  if (ctx.state === "suspended") ctx.resume();
  running = true;
  resyncNow();
  loop();
}

function stop() {
  running = false;
  if (rafId) { cancelAnimationFrame(rafId); rafId = null; }
  if (source) { try { source.stop(); } catch (e) {} source = null; }
}

function loop() {
  if (!running) return;
  let d = desiredPos() - currentPos();
  const dur = buffer.duration;
  if (d > dur / 2) d -= dur;
  if (d < -dur / 2) d += dur;
  if (Math.abs(d) > 0.03) resyncNow();
  rafId = requestAnimationFrame(loop);
}

export function getOffsetMs() {
  return Math.round(offsetSec * 1000);
}

export function teardown() {
  stop();
  if (video) {
    video.removeEventListener("play", start);
    video.removeEventListener("pause", stop);
    video.removeEventListener("seeking", onSeeking);
  }
  if (sliderEl) sliderEl.removeEventListener("input", applySlider);
  if (resetBtn) resetBtn.removeEventListener("click", onReset);
  if (ctx) { ctx.close(); ctx = null; }
  buffer = null;
  video = null;
  sliderEl = null;
  readoutEl = null;
  resetBtn = null;
}
