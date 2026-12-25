// Cells shared between pages and tabs (vibes/000009, milestone 3): the clipboard, a frame
// sent from a run view to the editor, and the editor's own field. Kept in IndexedDB (frames
// can be far larger than localStorage allows); a BroadcastChannel tells other tabs that the
// clipboard changed.
//
// A block: {width, height, n, data: Uint8Array(width * height)}, plus optional `source`
// (text: where it came from) and, for the editor import, `rule`.

const DB_NAME = "ca_gold_pan", STORE = "kv";
let dbPromise = null;

function db() {
  dbPromise ??= new Promise((resolve, reject) => {
    const r = indexedDB.open(DB_NAME, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
  return dbPromise;
}

async function request(mode, fn) {
  const store = (await db()).transaction(STORE, mode).objectStore(STORE);
  return new Promise((resolve, reject) => {
    const r = fn(store);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

export const idbGet = key => request("readonly", s => s.get(key));
export const idbSet = (key, value) => request("readwrite", s => s.put(value, key));
export const idbDelete = key => request("readwrite", s => s.delete(key));

const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("ca_gold_pan") : null;

export async function setClipboard(block) {
  await idbSet("clipboard", { width: block.width, height: block.height, n: block.n,
                              data: block.data, source: block.source ?? "" });
  channel?.postMessage({ type: "clipboard" });
}

export async function getClipboard() {
  return (await idbGet("clipboard")) ?? null;
}

// Calls `fn` when another tab changes the clipboard; returns the function that stops it.
export function onClipboardChange(fn) {
  if (!channel) return () => {};
  const handler = e => { if (e.data?.type === "clipboard") fn(); };
  channel.addEventListener("message", handler);
  return () => channel.removeEventListener("message", handler);
}

// A frame for the editor to take as its new field when it starts.
export async function sendToEditor(block) {
  await idbSet("editor.import", { width: block.width, height: block.height, n: block.n,
                                  data: block.data, rule: block.rule ?? null,
                                  source: block.source ?? "" });
}

// The frame sent to the editor, once (it is removed when taken), or null.
export async function takeEditorImport() {
  const block = (await idbGet("editor.import")) ?? null;
  if (block) await idbDelete("editor.import");
  return block;
}
