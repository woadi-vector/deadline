/**
 * The caller's OWN return-call memory, in this browser only (spec design §8).
 *
 * localStorage is shared by every tab of a browser profile, so lines are kept per line key,
 * and each tab remembers in sessionStorage which line it is. Nothing about the partner is
 * ever stored here. The nickname stays in the browser; the server never stores it.
 */

export type Phase = "first" | "return";
export type Done = "completed" | "neutral" | "closed" | "lost";

export interface Line {
  lineKey: string;
  nickname: string;
  callId?: string; // first call only
  phase: Phase;
  choice?: "yes" | "no"; // own confirmed choice
  returnAt?: number; // line time
  windowEnd?: number; // line time
  ringSeen?: boolean;
  reachedCall?: boolean;
  done?: Done;
  savedAt: number;
}

const LINES = "deadline.lines";
const ACTIVE = "deadline.activeLine";
const MAX_AGE_MS = 3 * 24 * 60 * 60_000;

function readAll(): Record<string, Line> {
  try {
    const all = JSON.parse(localStorage.getItem(LINES) ?? "{}") as Record<string, Line>;
    const now = Date.now();
    for (const [k, v] of Object.entries(all)) if (!v || now - v.savedAt > MAX_AGE_MS) delete all[k];
    return all;
  } catch {
    return {};
  }
}

function writeAll(all: Record<string, Line>): void {
  try {
    localStorage.setItem(LINES, JSON.stringify(all));
  } catch {
    /* storage full or blocked: the return call can't be remembered */
  }
}

export function allLines(): Line[] {
  return Object.values(readAll()).sort((a, b) => b.savedAt - a.savedAt);
}

export function saveLine(line: Line): Line {
  const all = readAll();
  const next = { ...line, savedAt: Date.now() };
  all[line.lineKey] = next;
  writeAll(all);
  return next;
}

export function updateLine(lineKey: string, patch: Partial<Line>): Line | null {
  const all = readAll();
  const cur = all[lineKey];
  if (!cur) return null;
  return saveLine({ ...cur, ...patch });
}

export function removeLine(lineKey: string): void {
  const all = readAll();
  delete all[lineKey];
  writeAll(all);
  if (activeKey() === lineKey) sessionStorage.removeItem(ACTIVE);
}

export function activeKey(): string | null {
  try {
    return sessionStorage.getItem(ACTIVE);
  } catch {
    return null;
  }
}

export function setActive(lineKey: string | null): void {
  try {
    if (lineKey) sessionStorage.setItem(ACTIVE, lineKey);
    else sessionStorage.removeItem(ACTIVE);
  } catch {
    /* ignore */
  }
}

/** The line this tab is, if known; otherwise the only pending line, if there's exactly one. */
export function resolveActive(): { line: Line | null; choices: Line[] } {
  const all = readAll();
  const k = activeKey();
  if (k && all[k]) return { line: all[k], choices: [] };
  const pending = Object.values(all).filter((l) => !l.done);
  if (pending.length === 1) {
    setActive(pending[0].lineKey);
    return { line: pending[0], choices: [] };
  }
  return { line: null, choices: pending.sort((a, b) => b.savedAt - a.savedAt) };
}

/** The text for an outcome already recorded in memory (never recomputed from a clock). */
export function doneText(done: Done): string {
  switch (done) {
    case "completed":
      return "Call ended.";
    case "neutral":
      return "Tonight\u2019s return window has closed.";
    case "lost":
      return "We couldn\u2019t find your place on the line.";
    case "closed":
      return "Thanks. This line is closed.";
  }
}

/** What a caller sees when the server says "closed", from their own memory only. */
export function closedMessage(line: Line, lineNow: number): { done: Done; text: string } {
  if (line.reachedCall) return { done: "completed", text: "Call ended." };
  if (line.choice === "no") return { done: "closed", text: "Thanks. This line is closed." };
  if (line.choice === "yes" && (line.ringSeen || (line.windowEnd !== undefined && lineNow >= line.windowEnd))) {
    return { done: "neutral", text: "Tonight\u2019s return window has closed." };
  }
  if (line.choice === "yes") return { done: "lost", text: "We couldn\u2019t find your place on the line." };
  return { done: "closed", text: "This line is closed." };
}

export async function returnPost(path: string, lineKey: string, body: unknown = {}): Promise<Response> {
  return fetch(path, {
    method: "POST",
    headers: { "content-type": "application/json", authorization: `Bearer ${lineKey}` },
    body: JSON.stringify(body),
  });
}
