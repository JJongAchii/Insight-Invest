"use client";

import { useSyncExternalStore } from "react";

const key = "insight-reading-library-seen";
const changed = "insight-reading-library-seen-change";

function through() {
  try { return window.localStorage.getItem(key) ?? ""; }
  catch { return ""; }
}

function subscribe(callback: () => void) {
  window.addEventListener("storage", callback);
  window.addEventListener(changed, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(changed, callback);
  };
}

export function markLibrarySeen(timestamp: string) {
  if (timestamp <= through()) return;
  try {
    window.localStorage.setItem(key, timestamp);
    window.dispatchEvent(new Event(changed));
  } catch { /* Private browsing can disable storage. Reading still works. */ }
}

export function useLibrarySeenThrough() {
  return useSyncExternalStore(subscribe, through, () => "");
}
