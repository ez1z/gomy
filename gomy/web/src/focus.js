// Pure helper for focus fallbacks: the first candidate that can take focus
// (still mounted and enabled), or null. Null entries are skipped.
export function firstFocusable(candidates) {
  return candidates.find((el) => el && el.isConnected && !el.disabled) ?? null;
}
