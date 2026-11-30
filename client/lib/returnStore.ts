/**
 * Return-call server state (server only). Spec: .kiro/specs/return-call/.
 *
 *  - Line registry (memory): the single line's open first call, its two callers, and
 *    whether the server observed them connected together.
 *  - Presence (memory): last heartbeat per caller ID; never persisted.
 *  - Pair records (file, client/.data/return-calls.json, gitignored): ONLY the PairRecord
 *    fields plus the demo clock offset. No keys, nicknames, IPs, audio, or transcripts.
 *
 * Every mutation runs under one in-process lock. A corrupt store fails closed (StoreError).
 */
import { createHash, randomBytes } from "node:crypto";
import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";

import {
  CLOSED,
  DEFAULT_CONFIG,
  answer as answerLogic,
  attemptActive,
  confirmChoice,
  newPair,
  readyToRing,
  shouldDelete,
  sideOf,
  tick,
  view as viewOf,
  type Choice,
  type PairRecord,
  type ReturnConfig,
  type View,
} from "./returnLogic";

export class StoreError extends Error {}

const STALE_CALLER_MS = 20_000; // a first-call caller not heard from in this long has left
const IN_CALL_ABSENT_MS = 30_000; // return call: both silent this long -> the call is over
const TOGETHER_CHECK_MS = 3_000;

function envMs(name: string, unitMs: number, fallback: number): number {
  const v = Number(process.env[name]);
  return Number.isFinite(v) && v > 0 ? v * unitMs : fallback;
}

/** Timing from the environment (spec NFR-R4); read when a pair is created. */
export function returnConfig(): ReturnConfig {
  return {
    choiceMs: envMs("RETURN_CHOICE_MINUTES", 60_000, DEFAULT_CONFIG.choiceMs),
    delayMs: envMs("RETURN_DELAY_MINUTES", 60_000, DEFAULT_CONFIG.delayMs),
    windowMs: envMs("RETURN_WINDOW_MINUTES", 60_000, DEFAULT_CONFIG.windowMs),
    ringMs: envMs("RETURN_RING_SECONDS", 1000, DEFAULT_CONFIG.ringMs),
    presenceMs: envMs("RETURN_PRESENCE_SECONDS", 1000, DEFAULT_CONFIG.presenceMs),
  };
}

export const demoEnabled = () => process.env.DEMO_CONTROLS === "1";

interface Caller {
  callerId: string;
  identity: string;
  lastSeen: number; // real ms
}
interface OpenCall {
  callId: string;
  callers: Caller[];
  seenTogether: boolean;
  lastCheck: number;
}
interface StoreFile {
  pairs: PairRecord[];
  demoOffsetMs: number;
}
interface State {
  call: OpenCall | null;
  presence: Map<string, number>;
  file: StoreFile | null; // loaded lazily
  lock: Promise<unknown>;
  operatorLost?: OperatorLost | null;
}
/** A line holder's page saw the worker heartbeat stop (message choice only, never access). */
interface OperatorLost {
  at: number; // real ms
  holder: string; // "call:<callId>" or "pair:<pairId>"
}

const g = globalThis as unknown as { __deadlineReturn?: State };
const S: State = (g.__deadlineReturn ??= { call: null, presence: new Map(), file: null, lock: Promise.resolve() });

// Statically scoped path. An env override made the bundler trace the whole project into the
// server output (production-build warning on next 16.4.6).
const STORE_PATH = path.join(process.cwd(), ".data", "return-calls.json");

function withLock<T>(fn: () => Promise<T>): Promise<T> {
  const run = S.lock.then(fn, fn);
  S.lock = run.catch(() => undefined);
  return run;
}

async function load(): Promise<StoreFile> {
  if (S.file) return S.file;
  let text: string;
  try {
    text = await readFile(STORE_PATH, "utf8");
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT") return (S.file = { pairs: [], demoOffsetMs: 0 });
    throw new StoreError("store unreadable");
  }
  try {
    const parsed = JSON.parse(text) as StoreFile;
    if (!Array.isArray(parsed.pairs) || typeof parsed.demoOffsetMs !== "number") throw new Error("shape");
    return (S.file = parsed);
  } catch {
    // Fail closed and keep the file for diagnosis (spec design §10).
    throw new StoreError("store corrupt");
  }
}

async function save(f: StoreFile): Promise<void> {
  await mkdir(path.dirname(STORE_PATH), { recursive: true });
  const tmp = `${STORE_PATH}.tmp`;
  await writeFile(tmp, JSON.stringify(f), "utf8");
  await rename(tmp, STORE_PATH);
}

export const realNow = () => Date.now();

export function newLineKey(): { lineKey: string; callerId: string } {
  const lineKey = randomBytes(32).toString("base64url");
  return { lineKey, callerId: callerIdOf(lineKey) };
}

export function callerIdOf(lineKey: string): string {
  return createHash("sha256").update(lineKey).digest("hex");
}

/** The caller ID from "Authorization: Bearer <lineKey>", or null. Keys are never logged. */
export function callerFromRequest(req: Request): string | null {
  const h = req.headers.get("authorization") ?? "";
  const m = /^Bearer ([A-Za-z0-9_-]{40,64})$/.exec(h);
  return m ? callerIdOf(m[1]) : null;
}

export interface Clocks {
  realNow: number;
  lineNow: number;
  demo: { enabled: boolean; offsetMs: number };
}

function clocks(f: StoreFile): Clocks {
  const r = realNow();
  return { realNow: r, lineNow: r + f.demoOffsetMs, demo: { enabled: demoEnabled(), offsetMs: f.demoOffsetMs } };
}

function present(callerId: string, now: number, cfg: ReturnConfig): boolean {
  const t = S.presence.get(callerId);
  return t !== undefined && now - t <= cfg.presenceMs;
}

/** Remove stale first-call callers; a seen-together call becomes a pair when a caller leaves. */
function sweepLine(f: StoreFile, c: Clocks): boolean {
  const call = S.call;
  if (!call) return false;
  let changed = false;
  const live = call.callers.filter((x) => c.realNow - x.lastSeen <= STALE_CALLER_MS);
  if (live.length < call.callers.length) {
    if (call.seenTogether) changed = createPairIfNeeded(f, call, c) || changed;
    call.callers = live;
  }
  if (call.callers.length === 0) S.call = null;
  return changed;
}

function createPairIfNeeded(f: StoreFile, call: OpenCall, c: Clocks): boolean {
  if (!call.seenTogether || call.callers.length < 2) return false;
  const ids = [call.callers[0].callerId, call.callers[1].callerId] as [string, string];
  if (f.pairs.some((p) => p.callerIds.includes(ids[0]) || p.callerIds.includes(ids[1]))) return false;
  f.pairs.push(newPair(randomBytes(16).toString("hex"), ids, c.realNow, c.lineNow, returnConfig()));
  call.seenTogether = false; // a pair is created once per call
  return true;
}

function sweepPairs(f: StoreFile, c: Clocks): boolean {
  const cfg = returnConfig();
  const before = f.pairs.length;
  f.pairs = f.pairs.filter((p) => {
    if (p.inCall) {
      const anyone = p.callerIds.some((id) => {
        const t = S.presence.get(id);
        return t !== undefined && c.realNow - t <= Math.max(cfg.presenceMs, IN_CALL_ABSENT_MS);
      });
      return anyone; // both gone: the return call is over (spec NFR-R2)
    }
    return !shouldDelete(p, c.realNow, c.lineNow);
  });
  return f.pairs.length !== before;
}

/** Is the line occupied, from the point of view of starting or joining a call? */
function lineOccupiedByFirstCall(): boolean {
  return S.call !== null && S.call.callers.length > 0;
}
function returnCallActive(f: StoreFile, lineNow: number): boolean {
  return f.pairs.some((p) => p.inCall || attemptActive(p, lineNow));
}

// ---------------------------------------------------------------------------
// First call (milestone-1 flow)
// ---------------------------------------------------------------------------

export type JoinResult = { callId: string } | "busy" | "operator_lost";

/** Does the holder named in an operator-lost report still occupy the line? */
function holderOccupies(f: StoreFile, holder: string, lineNow: number): boolean {
  if (holder.startsWith("call:")) return S.call !== null && `call:${S.call.callId}` === holder && S.call.callers.length > 0;
  const p = f.pairs.find((x) => `pair:${x.pairId}` === holder);
  return p !== undefined && (p.inCall || attemptActive(p, lineNow));
}

/**
 * The line is occupied. Is that because a crashed worker left the holders behind? True only
 * when a holder's page reported the worker heartbeat stopping, that holder still occupies the
 * line, and the worker listed now joined before the report (not a restarted worker). This only
 * chooses the message a new caller sees; it never frees a slot or grants anything.
 */
function busyBecauseOperatorLost(f: StoreFile, c: Clocks, operatorSince: number | null): boolean {
  const lost = S.operatorLost;
  if (!lost) return false;
  if (!holderOccupies(f, lost.holder, c.lineNow)) {
    S.operatorLost = null;
    return false;
  }
  return operatorSince === null || operatorSince <= lost.at;
}

/**
 * Called by the token route for a first-call pick-up. `operatorSince` is when the listed
 * worker joined the playout room (null if none is listed).
 */
export function joinLine(callerId: string, identity: string, operatorSince: number | null = null): Promise<JoinResult> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    const changed = sweepLine(f, c) || sweepPairs(f, c);
    if (changed) await save(f);
    const busy = () => (busyBecauseOperatorLost(f, c, operatorSince) ? "operator_lost" : "busy");
    if (returnCallActive(f, c.lineNow)) return busy();
    const caller: Caller = { callerId, identity, lastSeen: c.realNow };
    if (!S.call) {
      S.call = { callId: randomBytes(12).toString("hex"), callers: [caller], seenTogether: false, lastCheck: 0 };
      return { callId: S.call.callId };
    }
    if (S.call.callers.length >= 2) return busy();
    S.call.callers.push(caller);
    return { callId: S.call.callId };
  });
}

/**
 * Heartbeat during a first call. `together` asks LiveKit whether both identities are in the
 * playout room at once; only the server's own observation qualifies (spec FR-R1).
 */
export function callSeen(
  callerId: string,
  callId: string,
  together: (identities: string[]) => Promise<boolean>,
): Promise<boolean> {
  return withLock(async () => {
    const call = S.call;
    if (!call || call.callId !== callId) return false;
    const me = call.callers.find((x) => x.callerId === callerId);
    if (!me) return false;
    const now = realNow();
    me.lastSeen = now;
    if (call.callers.length === 2 && !call.seenTogether && now - call.lastCheck >= TOGETHER_CHECK_MS) {
      call.lastCheck = now;
      try {
        call.seenTogether = await together(call.callers.map((x) => x.identity));
      } catch {
        /* LiveKit unreachable: not observed */
      }
    }
    return true;
  });
}

/**
 * A line holder's page saw the worker heartbeat stop. Recorded only for a caller who holds the
 * line now (the open first call, or a pair in its ring or return call). It changes which message
 * a new caller gets on an occupied line; it never frees a slot. Returns whether it was recorded.
 */
export function reportOperatorLost(callerId: string): Promise<boolean> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    let holder: string | null = null;
    if (S.call && S.call.callers.some((x) => x.callerId === callerId)) holder = `call:${S.call.callId}`;
    else {
      const p = f.pairs.find((x) => sideOf(x, callerId) !== null && (x.inCall || attemptActive(x, c.lineNow)));
      if (p) holder = `pair:${p.pairId}`;
    }
    if (!holder) return false;
    S.operatorLost = { at: c.realNow, holder };
    return true;
  });
}

/** Hang-up of a first call. Returns this caller's return view. */
export function callEnded(callerId: string, callId: string): Promise<View & { clocks: Clocks }> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    let changed = false;
    const call = S.call;
    if (call && call.callId === callId && call.callers.some((x) => x.callerId === callerId)) {
      changed = createPairIfNeeded(f, call, c) || changed;
      call.callers = call.callers.filter((x) => x.callerId !== callerId);
      if (call.callers.length === 0) S.call = null;
    }
    if (changed) await save(f);
    return { ...pairView(f, callerId, c), clocks: c };
  });
}

// ---------------------------------------------------------------------------
// Return flow
// ---------------------------------------------------------------------------

function pairView(f: StoreFile, callerId: string, c: Clocks): View {
  const p = f.pairs.find((x) => sideOf(x, callerId) !== null);
  if (!p) return CLOSED; // unknown key, No caller, or deleted record: identical (spec NFR-R2)
  return viewOf(p, sideOf(p, callerId) as 0 | 1, c.realNow, c.lineNow);
}

/**
 * Status poll = presence heartbeat. May start the single ring attempt. `operatorPresent` is
 * only consulted when everything else is ready (it's a network call).
 */
export function status(callerId: string, operatorPresent: () => Promise<boolean>): Promise<View & { clocks: Clocks }> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    S.presence.set(callerId, c.realNow);
    let changed = sweepLine(f, c);
    changed = sweepPairs(f, c) || changed;
    const p = f.pairs.find((x) => sideOf(x, callerId) !== null);
    if (p) {
      const cfg = returnConfig();
      const pres: [boolean, boolean] = [present(p.callerIds[0], c.realNow, cfg), present(p.callerIds[1], c.realNow, cfg)];
      if (readyToRing(p, pres, c.realNow, c.lineNow) && !lineOccupiedByFirstCall()) {
        let op = false;
        try {
          op = await operatorPresent();
        } catch {
          op = false;
        }
        if (tick(p, pres, c.realNow, c.lineNow, true, op, cfg)) changed = true;
      }
    }
    if (changed) await save(f);
    return { ...pairView(f, callerId, c), clocks: c };
  });
}

export function choose(callerId: string, choice: Choice): Promise<View & { clocks: Clocks }> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    const p = f.pairs.find((x) => sideOf(x, callerId) !== null);
    if (p && confirmChoice(p, sideOf(p, callerId) as 0 | 1, choice, c.realNow)) {
      sweepPairs(f, c);
      await save(f);
    }
    return { ...pairView(f, callerId, c), clocks: c };
  });
}

/** Answer the ring or rejoin the return call. True if tokens may be issued. */
export function answerRing(callerId: string): Promise<boolean> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    const p = f.pairs.find((x) => sideOf(x, callerId) !== null);
    if (!p) return false;
    const ok = answerLogic(p, sideOf(p, callerId) as 0 | 1, c.lineNow);
    if (ok) {
      S.presence.set(callerId, c.realNow);
      await save(f);
    }
    return ok;
  });
}

/** End of the return call: the opportunity is over; delete the record. */
export function hangupReturn(callerId: string): Promise<void> {
  return withLock(async () => {
    const f = await load();
    const before = f.pairs.length;
    f.pairs = f.pairs.filter((x) => !(sideOf(x, callerId) !== null && (x.inCall || x.answered.some(Boolean))));
    if (f.pairs.length !== before) await save(f);
  });
}

export function demoAdvance(callerId: string): Promise<Clocks | null> {
  return withLock(async () => {
    const f = await load();
    const c = clocks(f);
    const p = f.pairs.find((x) => sideOf(x, callerId) !== null);
    if (!p) return null;
    const side = sideOf(p, callerId) as 0 | 1;
    if (p.choices[side] !== "yes") return null; // shown only to Yes callers
    const needed = p.returnAt - c.realNow;
    if (needed > f.demoOffsetMs) {
      f.demoOffsetMs = needed;
      await save(f);
    }
    return clocks(f);
  });
}

export function demoReset(): Promise<Clocks> {
  return withLock(async () => {
    const f = await load();
    f.demoOffsetMs = 0;
    await save(f);
    return clocks(f);
  });
}

export function currentClocks(): Promise<Clocks> {
  return withLock(async () => clocks(await load()));
}
