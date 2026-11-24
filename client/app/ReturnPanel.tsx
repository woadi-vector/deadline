"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { startRinging, stopRinging } from "@/lib/phoneAudio";
import { closedMessage, doneText, returnPost, updateLine, type Line } from "@/lib/returnMemory";

export type Demo = { enabled: boolean; offsetMs: number };

type ServerView =
  | { view: "choose"; choiceDeadline: number }
  | { view: "instructions"; returnAt: number; windowEnd: number }
  | { view: "waiting"; returnAt: number; windowEnd: number }
  | { view: "ringing"; ringEndsAt: number; answered: boolean }
  | { view: "in_call" }
  | { view: "closed" };
type Reply = ServerView & { lineNow: number; demo: Demo };

const POLL_MS = 3000;

// Explicit fields: dateStyle/timeStyle can't be combined with timeZoneName (throws RangeError).
const fmtWhen = (t: number) =>
  new Intl.DateTimeFormat(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(new Date(t));
const fmtTime = (t: number) =>
  new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(new Date(t));

/**
 * The return-call flow for one line (this caller). Renders only what the server sends, plus
 * this caller's own memory. Polling /api/return/status is also the presence heartbeat.
 */
export default function ReturnPanel(props: {
  line: Line;
  ringerOn: boolean;
  onAnswer: (line: Line) => Promise<void>;
  onDemo: (d: Demo) => void;
  onFinished: () => void;
}) {
  const { onAnswer, onDemo, onFinished, ringerOn } = props;
  const [line, setLine] = useState<Line>(props.line);
  const [reply, setReply] = useState<Reply | null>(null);
  const [selection, setSelection] = useState<"yes" | "no" | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const lineRef = useRef(line);
  useEffect(() => {
    lineRef.current = line;
  }, [line]);
  const answeringRef = useRef(false);

  const remember = useCallback((patch: Partial<Line>) => {
    const next = updateLine(lineRef.current.lineKey, patch);
    if (next) {
      lineRef.current = next;
      setLine(next);
    }
  }, []);

  const apply = useCallback(
    (r: Reply) => {
      setReply(r);
      onDemo(r.demo);
      if (r.view === "instructions" || r.view === "waiting") {
        const l = lineRef.current;
        if (l.returnAt !== r.returnAt || l.windowEnd !== r.windowEnd) remember({ returnAt: r.returnAt, windowEnd: r.windowEnd });
      }
      if (r.view === "ringing" && !lineRef.current.ringSeen) remember({ ringSeen: true });
      if (r.view === "closed") {
        const { done } = closedMessage(lineRef.current, r.lineNow);
        if (lineRef.current.done !== done) remember({ done });
      }
    },
    [onDemo, remember],
  );

  const poll = useCallback(async () => {
    try {
      const res = await returnPost("/api/return/status", lineRef.current.lineKey);
      if (res.status === 503) {
        setNote("The return line is unavailable right now. Your place is kept; this page will keep trying.");
        return;
      }
      if (res.ok) {
        setNote(null);
        apply((await res.json()) as Reply);
      }
    } catch {
      setNote("Can't reach the switchboard. This page will keep trying.");
    }
  }, [apply]);

  useEffect(() => {
    if (line.done) return; // finished lines don't heartbeat
    void poll();
    const id = window.setInterval(poll, POLL_MS);
    return () => window.clearInterval(id);
  }, [poll, line.done]);

  const ringing = reply?.view === "ringing";
  useEffect(() => {
    if (ringing && ringerOn) startRinging();
    else stopRinging();
    return () => stopRinging();
  }, [ringing, ringerOn]);

  const doAnswer = useCallback(async () => {
    if (answeringRef.current) return;
    answeringRef.current = true;
    setBusy(true);
    try {
      stopRinging();
      await onAnswer(lineRef.current);
    } finally {
      answeringRef.current = false;
      setBusy(false);
    }
  }, [onAnswer]);

  // Refresh after answering (or during the call): rejoin the same attempt automatically.
  useEffect(() => {
    if (!reply) return;
    if (reply.view === "in_call" || (reply.view === "ringing" && reply.answered)) void doAnswer();
  }, [reply, doAnswer]);

  const confirm = async () => {
    if (!selection || busy) return;
    setBusy(true);
    try {
      const res = await returnPost("/api/return/choose", line.lineKey, { choice: selection });
      if (res.ok) {
        remember({ choice: selection });
        apply((await res.json()) as Reply);
      } else setNote("Couldn't record your choice. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const advance = async () => {
    const res = await returnPost("/api/demo/advance", line.lineKey);
    if (res.ok) await poll();
  };

  const demoControl =
    reply?.demo.enabled && (reply.view === "instructions" || reply.view === "waiting") ? (
      <div className="demobox">
        <button className="btn ghost small" onClick={() => void advance()} data-testid="demo-advance">
          DEMO — Advance to tomorrow&apos;s call time
        </button>
        <p className="audiocheck-note">
          Moves this test server&apos;s clock forward. Both callers must still choose Yes and come back.
        </p>
      </div>
    ) : null;

  let body: ReactNode = <p className="meta">Checking the line…</p>;
  if (line.done && reply?.view !== "ringing" && reply?.view !== "in_call") {
    const text = doneText(line.done); // recorded outcome; never recomputed from a clock
    body = (
      <>
        <div className="state" data-testid="return-final">{text}</div>
        <button className="btn ghost small" onClick={onFinished}>
          Back to the line
        </button>
      </>
    );
  } else if (reply) {
    switch (reply.view) {
      case "choose":
        body = (
          <>
            <div className="state">Talk again?</div>
            <p className="meta">
              Your choice is private. Choose by {fmtTime(reply.choiceDeadline)}. Once you confirm, it&apos;s final.
            </p>
            <div className="choice" role="radiogroup" aria-label="Talk again?">
              <label>
                <input type="radio" name="again" checked={selection === "yes"} onChange={() => setSelection("yes")} /> Yes
              </label>
              <label>
                <input type="radio" name="again" checked={selection === "no"} onChange={() => setSelection("no")} /> No
              </label>
            </div>
            <button className="btn" onClick={() => void confirm()} disabled={!selection || busy} data-testid="confirm-choice">
              Confirm choice
            </button>
          </>
        );
        break;
      case "instructions":
      case "waiting":
        body = (
          <>
            <div className="state" data-testid="return-view">
              {reply.view === "instructions" ? "Your return call" : "Your line is open"}
            </div>
            <p className="meta" data-testid="return-time">
              {fmtWhen(reply.returnAt)}, until {fmtTime(reply.windowEnd)}.
            </p>
            <p className="meta">Come back using this browser.</p>
            <p className="meta">
              {reply.view === "instructions"
                ? "If you both come back during that time, the line will ring."
                : "Keep this page open. If you both come back during this time, the line will ring."}
            </p>
            {demoControl}
          </>
        );
        break;
      case "ringing":
        body = (
          <>
            <div className="state" data-testid="return-view">
              <span className="pulse" aria-hidden="true" /> {reply.answered ? "Connecting…" : "Ringing"}
            </div>
            <button className="btn" onClick={() => void doAnswer()} disabled={busy || reply.answered} data-testid="answer">
              Answer
            </button>
          </>
        );
        break;
      case "in_call":
        body = <p className="meta">Rejoining the call…</p>;
        break;
      case "closed": {
        const { text } = closedMessage(line, reply.lineNow);
        body = (
          <>
            <div className="state" data-testid="return-final">{text}</div>
            <button className="btn ghost small" onClick={onFinished}>
              Back to the line
            </button>
          </>
        );
        break;
      }
    }
  }

  return (
    <div className="status return" role="status" aria-live="polite" data-testid="return-panel">
      {body}
      {note && <p className="nick-hint">{note}</p>}
    </div>
  );
}
