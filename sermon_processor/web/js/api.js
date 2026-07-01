// Fetch wrappers over the Flask server's /api/* routes. No state, no DOM.

async function post(url, body) {
  const opts = { method: "POST" };
  if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  return (await fetch(url, opts)).json();
}

export const health = async () => (await fetch("/api/health")).json();
export const pickFile = () => post("/api/pick-file");
export const loadSyncClip = (centerSec, windowSec = 12) =>
  post("/api/sync-clip", { center_sec: centerSec, window_sec: windowSec });
export const setParams = (params) => post("/api/set-params", params);
export const startProcess = () => post("/api/process");
export const getProgress = async () => (await fetch("/api/progress")).json();
export const finalize = (copyNetwork) => post("/api/finalize", { copy_network: copyNetwork });
