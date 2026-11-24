/**
 * Return-call rules (pure; no I/O, no imports). Spec: .kiro/specs/return-call/.
 *
 * Two clocks, always passed in:
 *   realNow  wall time: choice deadline, presence
 *   lineNow  real + demo offset: return time, arrival window, ring timeout, deletion
 *
 * PRIVACY RULE: views before a ring are built by preRingView() from the caller's OWN half
 * only. It can't read the partner's choice or presence. Only the ring logic reads both halves.
 */

export type Choice = "yes" | "no";

export interface ReturnConfig {
  choiceMs: number; // time to confirm a choice after hang-up (real)
  delayMs: number; // hang-up -> return time (line)
  windowMs: number; // arrival window: the ring attempt may START only inside it (line)
  ringMs: number; // ring attempt timeout (line)
  presenceMs: number; // heartbeat freshness (real)
}

export const DEFAULT_CONFIG: ReturnConfig = {
  choiceMs: 30 * 60_000,
  delayMs: 24 * 60 * 60_000,
  windowMs: 15 * 60_000,
  ringMs: 45_000,
  presenceMs: 15_000,
};

/** Stored record: the complete list of fields (spec NFR-R1). */
export interface PairRecord {
  pairId: string; // random, opaque
  callerIds: [string, string]; // sha256(lineKey); keys are never stored
  choices: [Choice | null, Choice | null];
  choiceDeadline: number; // real ms
  returnAt: number; // line ms
  windowEnd: number; // line ms
  expiresAt: number; // line ms: when the opportunity ends if nothing else happens
  attemptUsed: boolean; // at most one ring attempt per pair
  ringStartedAt: number | null; // line ms
  ringEndsAt: number | null; // line ms (original timeout; never extended)
  answered: [boolean, boolean];
  inCall: boolean;
}

/** What a caller may see of their own half. Deliberately has no partner fields. */
export interface OwnHalf {
  choice: Choice | null;
  choiceDeadline: number;
  returnAt: number;
  windowEnd: number;
}

export type View =
  | { view: "choose"; choiceDeadline: number }
  | { view: "instructions"; returnAt: number; windowEnd: number }
  | { view: "waiting"; returnAt: number; windowEnd: number }
  | { view: "ringing"; ringEndsAt: number; answered: boolean }
  | { view: "in_call" }
  | { view: "closed" };

export const CLOSED: View = Object.freeze({ view: "closed" }) as View;

export function newPair(
  pairId: string,
  callerIds: [string, string],
  hangupReal: number,
  hangupLine: number,
  cfg: ReturnConfig,
): PairRecord {
  const returnAt = hangupLine + cfg.delayMs;
  const windowEnd = returnAt + cfg.windowMs;
  return {
    pairId,
    callerIds,
    choices: [null, null],
    choiceDeadline: hangupReal + cfg.choiceMs,
    returnAt,
    windowEnd,
    expiresAt: windowEnd,
    attemptUsed: false,
    ringStartedAt: null,
    ringEndsAt: null,
    answered: [false, false],
    inCall: false,
  };
}

export function sideOf(rec: PairRecord, callerId: string): 0 | 1 | null {
  if (rec.callerIds[0] === callerId) return 0;
  if (rec.callerIds[1] === callerId) return 1;
  return null;
}

/** A missing choice after the deadline counts as "no" (spec FR-R2). */
export function effectiveChoice(c: Choice | null, choiceDeadline: number, realNow: number): Choice | null {
  if (c !== null) return c;
  return realNow >= choiceDeadline ? "no" : null;
}

export function ownHalf(rec: PairRecord, side: 0 | 1): OwnHalf {
  return {
    choice: rec.choices[side],
    choiceDeadline: rec.choiceDeadline,
    returnAt: rec.returnAt,
    windowEnd: rec.windowEnd,
  };
}

/** Views before any ring. Reads ONLY the caller's own half (privacy rule; test AT-R2). */
export function preRingView(own: OwnHalf, realNow: number, lineNow: number): View {
  const c = effectiveChoice(own.choice, own.choiceDeadline, realNow);
  if (c === null) return { view: "choose", choiceDeadline: own.choiceDeadline };
  if (c === "no") return CLOSED;
  if (lineNow < own.returnAt) return { view: "instructions", returnAt: own.returnAt, windowEnd: own.windowEnd };
  if (lineNow < own.windowEnd) return { view: "waiting", returnAt: own.returnAt, windowEnd: own.windowEnd };
  return CLOSED; // the client shows "Tonight's return window has closed." from its own memory
}

export function attemptActive(rec: PairRecord, lineNow: number): boolean {
  return rec.ringStartedAt !== null && rec.ringEndsAt !== null && lineNow < rec.ringEndsAt && !rec.inCall;
}

export function view(rec: PairRecord, side: 0 | 1, realNow: number, lineNow: number): View {
  if (rec.inCall && rec.answered[side]) return { view: "in_call" };
  if (attemptActive(rec, lineNow)) return { view: "ringing", ringEndsAt: rec.ringEndsAt as number, answered: rec.answered[side] };
  if (rec.attemptUsed) return CLOSED; // attempt finished (or the call ended): opportunity over
  return preRingView(ownHalf(rec, side), realNow, lineNow);
}

/** Choice/presence/window part of the start condition (line and operator checked by the caller). */
export function readyToRing(rec: PairRecord, present: [boolean, boolean], realNow: number, lineNow: number): boolean {
  if (rec.attemptUsed) return false;
  const a = effectiveChoice(rec.choices[0], rec.choiceDeadline, realNow);
  const b = effectiveChoice(rec.choices[1], rec.choiceDeadline, realNow);
  return a === "yes" && b === "yes" && present[0] && present[1] && lineNow >= rec.returnAt && lineNow < rec.windowEnd;
}

/** Start the single ring attempt. Call only when readyToRing() and the line is free. */
export function startAttempt(rec: PairRecord, lineNow: number, cfg: ReturnConfig): void {
  if (rec.attemptUsed) return;
  rec.attemptUsed = true;
  rec.ringStartedAt = lineNow;
  rec.ringEndsAt = lineNow + cfg.ringMs;
  rec.expiresAt = rec.ringEndsAt;
}

/**
 * One evaluation step. Starts the attempt only if ready AND the line is free AND the operator
 * is present. A busy line or absent operator does not use up the attempt (spec FR-R5a).
 * Returns true if the attempt started on this step.
 */
export function tick(
  rec: PairRecord,
  present: [boolean, boolean],
  realNow: number,
  lineNow: number,
  lineFree: boolean,
  operator: boolean,
  cfg: ReturnConfig,
): boolean {
  if (!readyToRing(rec, present, realNow, lineNow)) return false;
  if (!lineFree || !operator) return false;
  startAttempt(rec, lineNow, cfg);
  return true;
}

/** Answer the ring (or rejoin an ongoing return call). Returns false if not allowed. */
export function answer(rec: PairRecord, side: 0 | 1, lineNow: number): boolean {
  if (rec.inCall) return rec.answered[side];
  if (!attemptActive(rec, lineNow)) return false;
  rec.answered[side] = true;
  if (rec.answered[0] && rec.answered[1]) rec.inCall = true;
  return true;
}

export function confirmChoice(rec: PairRecord, side: 0 | 1, choice: Choice, realNow: number): boolean {
  if (rec.choices[side] !== null) return false; // final once confirmed
  if (realNow >= rec.choiceDeadline) return false;
  rec.choices[side] = choice;
  return true;
}

/**
 * Should the record be deleted now (spec NFR-R2)? A connected return call is deleted by
 * hang-up or absence, outside this function.
 */
export function shouldDelete(rec: PairRecord, realNow: number, lineNow: number): boolean {
  if (rec.inCall) return false;
  const a = effectiveChoice(rec.choices[0], rec.choiceDeadline, realNow);
  const b = effectiveChoice(rec.choices[1], rec.choiceDeadline, realNow);
  if (a !== "yes" && b !== "yes" && a !== null && b !== null) return true; // no Yes can ever exist
  if (rec.attemptUsed) return !attemptActive(rec, lineNow); // attempt expired unanswered
  return lineNow >= rec.windowEnd; // any Yes: kept until the window end, whatever the partner chose
}
