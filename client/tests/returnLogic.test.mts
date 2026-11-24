// Return-call rule tests (pure logic, injected clocks). Run from client/:
//   node --test tests/
// Uses Node's built-in TypeScript type stripping (Node >= 22.18 / 24).
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  CLOSED,
  DEFAULT_CONFIG as CFG,
  answer,
  confirmChoice,
  newPair,
  preRingView,
  shouldDelete,
  tick,
  view,
  type OwnHalf,
  type PairRecord,
} from "../lib/returnLogic.ts";

const T0 = 1_800_000_000_000; // hang-up, real = line (no demo offset)
const MIN = 60_000;
const pair = (): PairRecord => newPair("p1", ["A", "B"], T0, T0, CFG);
const RET = T0 + CFG.delayMs;
const END = RET + CFG.windowMs;
const BOTH: [boolean, boolean] = [true, true];
const json = (v: unknown) => JSON.stringify(v);

/** Every view A sees at the given times, with B in a given state. */
function timelineA(bChoice: "yes" | "no" | null, bPresent: boolean): string[] {
  const r = pair();
  confirmChoice(r, 0, "yes", T0 + MIN);
  if (bChoice) confirmChoice(r, 1, bChoice, T0 + 2 * MIN);
  const out: string[] = [];
  for (const t of [T0 + 5 * MIN, RET - MIN, RET, RET + 7 * MIN, END - 1, END, END + MIN]) {
    tick(r, [true, bPresent], t, t, true, true, CFG);
    out.push(json(shouldDelete(r, t, t) ? CLOSED : view(r, 0, t, t)));
  }
  return out;
}

test("AT-R1: a Yes caller's views are byte-identical whatever the partner chose", () => {
  const yesAbsent = timelineA("yes", false);
  assert.deepEqual(timelineA("no", true), yesAbsent);
  assert.deepEqual(timelineA(null, true), yesAbsent);
  assert.deepEqual(timelineA("no", false), yesAbsent);
});

test("AT-R2: the pre-ring view builder never reads partner data", () => {
  const own: OwnHalf = { choice: "yes", choiceDeadline: T0 + CFG.choiceMs, returnAt: RET, windowEnd: END };
  const trap = new Proxy(own, {
    get(target, key) {
      if (!(key in target)) throw new Error(`partner field read: ${String(key)}`);
      return Reflect.get(target, key);
    },
  });
  for (const t of [T0, RET, END]) assert.doesNotThrow(() => preRingView(trap, t, t));
});

test("AT-R3: the attempt starts only with both Yes, both present, inside the window, line free, operator up", () => {
  const cases: Array<[string, (r: PairRecord) => void, [boolean, boolean], number, boolean, boolean, boolean]> = [
    ["all conditions", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, BOTH, RET + MIN, true, true, true],
    ["partner no", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "no", T0); }, BOTH, RET + MIN, true, true, false],
    ["partner unchosen", (r) => { confirmChoice(r, 0, "yes", T0); }, BOTH, RET + MIN, true, true, false],
    ["partner absent", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, [true, false], RET + MIN, true, true, false],
    ["before the window", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, BOTH, RET - 1, true, true, false],
    ["after the window", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, BOTH, END, true, true, false],
    ["line busy", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, BOTH, RET + MIN, false, true, false],
    ["operator down", (r) => { confirmChoice(r, 0, "yes", T0); confirmChoice(r, 1, "yes", T0); }, BOTH, RET + MIN, true, false, false],
  ];
  for (const [name, setup, present, t, free, op, want] of cases) {
    const r = pair();
    setup(r);
    assert.equal(tick(r, present, t, t, free, op, CFG), want, name);
  }
});

test("AT-R4: at most one attempt; refreshes resume it with the original timeout; expiry ends it for good", () => {
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "yes", T0);
  const start = RET + 2 * MIN;
  assert.equal(tick(r, BOTH, start, start, true, true, CFG), true);
  const firstEnds = r.ringEndsAt;
  // repeated status checks / a refresh 10 s later: same attempt, same timeout
  for (const dt of [1000, 5000, 10_000]) {
    assert.equal(tick(r, BOTH, start + dt, start + dt, true, true, CFG), false);
    assert.deepEqual(view(r, 0, start + dt, start + dt), { view: "ringing", ringEndsAt: firstEnds, answered: false });
  }
  // expiry unanswered: finished; no second ring even though the window is still open
  const after = (firstEnds as number) + 1;
  assert.equal(tick(r, BOTH, after, after, true, true, CFG), false);
  assert.ok(after < END);
  assert.equal(shouldDelete(r, after, after), true);
  assert.deepEqual(view(r, 0, after, after), CLOSED);
});

test("AT-R5: a ring started in minute 14 can be answered after the window closes; the call continues", () => {
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "yes", T0);
  const m14 = RET + 14 * MIN + 30_000;
  assert.equal(tick(r, BOTH, m14, m14, true, true, CFG), true);
  const late = END + 10_000; // past the window, before the ring timeout
  assert.ok(late < (r.ringEndsAt as number));
  assert.equal(answer(r, 0, late), true);
  assert.equal(answer(r, 1, late + 1000), true);
  assert.equal(r.inCall, true);
  const muchLater = END + 30 * MIN;
  assert.equal(shouldDelete(r, muchLater, muchLater), false);
  assert.deepEqual(view(r, 0, muchLater, muchLater), { view: "in_call" });
});

test("AT-R6: arriving after the window never starts an attempt", () => {
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "yes", T0);
  assert.equal(tick(r, BOTH, END + 1000, END + 1000, true, true, CFG), false);
  assert.equal(shouldDelete(r, END + 1000, END + 1000), true);
});

test("AT-R7/AT-R8: decline and no-show give the lone Yes caller the same views at the same times", () => {
  assert.deepEqual(timelineA("no", true), timelineA("yes", false));
});

test("AT-R9: a No caller always sees closed and can't answer", () => {
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "no", T0);
  for (const t of [T0 + MIN, RET, RET + MIN, END]) {
    tick(r, BOTH, t, t, true, true, CFG);
    assert.deepEqual(view(r, 1, t, t), CLOSED);
    assert.equal(answer(r, 1, t), false);
  }
});

test("AT-R11: deletion times never depend on the partner's choice when a Yes exists", () => {
  const delAt = (b: "yes" | "no" | null): number => {
    const r = pair();
    confirmChoice(r, 0, "yes", T0);
    if (b) confirmChoice(r, 1, b, T0);
    for (let t = T0; t <= END + MIN; t += 30_000) if (shouldDelete(r, t, t)) return t;
    return -1;
  };
  assert.equal(delAt("no"), delAt(null));
  assert.ok(delAt("no") >= END);
  // neither Yes: deleted at the choice deadline (or as soon as both said No)
  const r = pair();
  assert.equal(shouldDelete(r, T0 + CFG.choiceMs - 1, T0 + CFG.choiceMs - 1), false);
  assert.equal(shouldDelete(r, T0 + CFG.choiceMs, T0 + CFG.choiceMs), true);
  const n = pair();
  confirmChoice(n, 0, "no", T0);
  confirmChoice(n, 1, "no", T0);
  assert.equal(shouldDelete(n, T0 + 1, T0 + 1), true);
});

test("FR-R2: a confirmed choice is final; none after the deadline; missing = No", () => {
  const r = pair();
  assert.equal(confirmChoice(r, 0, "yes", T0), true);
  assert.equal(confirmChoice(r, 0, "no", T0 + 1), false);
  assert.equal(r.choices[0], "yes");
  assert.equal(confirmChoice(r, 1, "yes", T0 + CFG.choiceMs), false);
  assert.deepEqual(view(r, 1, T0 + CFG.choiceMs, T0 + CFG.choiceMs), CLOSED);
});

test("FR-R5a: a busy line preserves the attempt; it rings when the line frees", () => {
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "yes", T0);
  const t = RET + MIN;
  assert.equal(tick(r, BOTH, t, t, false, true, CFG), false);
  assert.equal(r.attemptUsed, false);
  assert.deepEqual(view(r, 0, t, t), { view: "waiting", returnAt: RET, windowEnd: END });
  assert.equal(tick(r, BOTH, t + MIN, t + MIN, true, true, CFG), true);
});

test("AT-R15: timing comes from config at creation and is stored as instants", () => {
  const cfg = { ...CFG, choiceMs: 5 * MIN, delayMs: 10 * MIN, windowMs: 2 * MIN, ringMs: 20_000 };
  const r = newPair("p2", ["A", "B"], T0, T0, cfg);
  assert.equal(r.choiceDeadline, T0 + 5 * MIN);
  assert.equal(r.returnAt, T0 + 10 * MIN);
  assert.equal(r.windowEnd, T0 + 12 * MIN);
  confirmChoice(r, 0, "yes", T0);
  confirmChoice(r, 1, "yes", T0);
  tick(r, BOTH, r.returnAt, r.returnAt, true, true, cfg);
  assert.equal(r.ringEndsAt, r.returnAt + 20_000);
});

test("demo clock: line time drives the schedule, real time drives the choice deadline", () => {
  const offset = CFG.delayMs; // advanced a day
  const r = pair();
  confirmChoice(r, 0, "yes", T0);
  // B can still choose within real time even though line time is at the return window
  assert.equal(confirmChoice(r, 1, "yes", T0 + 5 * MIN), true);
  const real = T0 + 6 * MIN;
  assert.equal(tick(r, BOTH, real, real + offset, true, true, CFG), true);
});
