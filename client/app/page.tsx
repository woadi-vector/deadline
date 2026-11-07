"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Room, RoomEvent, Track } from "livekit-client";

import {
  contextState,
  ensureContext,
  outputLevel,
  playTestTone,
  remoteLevelMeter,
  setToneSink,
  startRinging,
  stopRinging,
} from "@/lib/phoneAudio";

type Status =
  | "idle"
  | "connecting"
  | "ringing"
  | "connected"
  | "reconnecting"
  | "ended"
  | "unavailable";

/** How long to wait for the relay worker before telling the caller it's unstaffed. */
const OPERATOR_WAIT_MS = 6000;
/** The worker sends a liveness heartbeat every second; this much silence means it's gone. */
const HEARTBEAT_STALE_MS = 3500;

type SinkAudio = HTMLAudioElement & { setSinkId?: (id: string) => Promise<void>; sinkId?: string };

type RemoteDiag = {
  track: boolean;
  element: string;
  advancing: boolean;
  blocked: boolean;
  level: number;
  lastPlayError: string | null;
};

const EMPTY_DIAG: RemoteDiag = {
  track: false,
  element: "no track",
  advancing: false,
  blocked: false,
  level: 0,
  lastPlayError: null,
};

const pct = (v: number) => `${Math.min(100, Math.round(v * 300))}%`;

export default function Home() {
  const [nickname, setNickname] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [relayTest, setRelayTest] = useState(false);
  const [toneTest, setToneTest] = useState(false);
  const [ringerOn, setRingerOn] = useState(true);
  const [outputs, setOutputs] = useState<MediaDeviceInfo[]>([]);
  const [outputId, setOutputId] = useState("default");
  const [sinkSupported, setSinkSupported] = useState(true);
  const [tonePeak, setTonePeak] = useState<number | null>(null);
  const [ctxState, setCtxState] = useState("not created");
  const [diag, setDiag] = useState<RemoteDiag>(EMPTY_DIAG);

  const ingestRef = useRef<Room | null>(null);
  const playoutRef = useRef<Room | null>(null);
  const audioRef = useRef<SinkAudio | null>(null);
  const operatorTimerRef = useRef<number | null>(null);
  const tickRef = useRef<number | null>(null);
  const hangingUpRef = useRef(false);
  const remoteMeterRef = useRef<(() => number) | null>(null);
  const lastPlayErrorRef = useRef<string | null>(null);

  // call timer
  useEffect(() => {
    if (status !== "connected") {
      setSeconds(0);
      return;
    }
    const start = Date.now();
    const id = window.setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [status]);

  // Ringtone: audible ringback while waiting for the other caller (visual pulse stays too).
  useEffect(() => {
    if (status === "ringing" && ringerOn) startRinging();
    else stopRinging();
    return () => stopRinging();
  }, [status, ringerOn]);

  // Remote playback diagnostics, sampled while a call is up.
  useEffect(() => {
    if (status === "idle" || status === "ended" || status === "unavailable") return;
    let peak = 0;
    let lastTime = -1;
    let n = 0;
    const id = window.setInterval(() => {
      const el = audioRef.current;
      const level = remoteMeterRef.current ? remoteMeterRef.current() : 0;
      peak = Math.max(peak * 0.9, level);
      n += 1;
      if (n % 4 !== 0) return; // update the panel about once a second
      const ct = el ? el.currentTime : 0;
      const advancing = !!el && !el.paused && ct > lastTime + 0.2;
      lastTime = ct;
      setCtxState(contextState());
      setDiag({
        track: !!(el && el.srcObject),
        element: !el?.srcObject ? "no track" : el.paused ? "paused" : "playing",
        advancing,
        blocked: !!playoutRef.current && !playoutRef.current.canPlaybackAudio,
        level: peak,
        lastPlayError: lastPlayErrorRef.current,
      });
    }, 250);
    return () => window.clearInterval(id);
  }, [status]);

  const refreshOutputs = useCallback(async () => {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      setOutputs(devices.filter((d) => d.kind === "audiooutput"));
    } catch {
      setOutputs([]);
    }
    setSinkSupported(typeof (HTMLMediaElement.prototype as SinkAudio).setSinkId === "function");
  }, []);

  // Read-only hook for local diagnostics/E2E: levels and states only, no audio data.
  useEffect(() => {
    (window as unknown as { __deadlineAudio?: object }).__deadlineAudio = { outputLevel, contextState };
  }, []);

  useEffect(() => {
    void refreshOutputs();
    navigator.mediaDevices?.addEventListener?.("devicechange", refreshOutputs);
    return () => navigator.mediaDevices?.removeEventListener?.("devicechange", refreshOutputs);
  }, [refreshOutputs]);

  const chooseOutput = useCallback(async (id: string) => {
    setOutputId(id);
    const el = audioRef.current;
    try {
      if (el?.setSinkId) await el.setSinkId(id === "default" ? "" : id);
      await setToneSink(id);
    } catch (e) {
      setError(`Couldn't switch output: ${e instanceof Error ? e.message : String(e)}`);
    }
  }, []);

  const testSound = useCallback(() => {
    ensureContext(); // inside the click: allowed to start audio
    playTestTone();
    setCtxState(contextState());
    let peak = 0;
    const start = performance.now();
    const sample = () => {
      peak = Math.max(peak, outputLevel());
      if (performance.now() - start < 1400) requestAnimationFrame(sample);
      else {
        setTonePeak(peak);
        setCtxState(contextState());
      }
    };
    requestAnimationFrame(sample);
  }, []);

  const clearOperatorTimer = () => {
    if (operatorTimerRef.current !== null) {
      window.clearTimeout(operatorTimerRef.current);
      operatorTimerRef.current = null;
    }
  };

  const teardown = useCallback(async () => {
    clearOperatorTimer();
    stopRinging();
    if (tickRef.current !== null) {
      window.clearInterval(tickRef.current);
      tickRef.current = null;
    }
    remoteMeterRef.current = null;
    const rooms = [playoutRef.current, ingestRef.current];
    playoutRef.current = null;
    ingestRef.current = null;
    for (const r of rooms) {
      try {
        await r?.disconnect();
      } catch {
        /* ignore */
      }
    }
    setDiag(EMPTY_DIAG);
  }, []);

  const operatorUnavailable = useCallback(async () => {
    hangingUpRef.current = true;
    await teardown();
    setStatus("unavailable");
  }, [teardown]);

  const enableCallSound = useCallback(async () => {
    try {
      await playoutRef.current?.startAudio();
      await audioRef.current?.play();
      lastPlayErrorRef.current = null;
    } catch (e) {
      lastPlayErrorRef.current = e instanceof Error ? `${e.name}: ${e.message}` : String(e);
    }
  }, []);

  const pickUp = useCallback(async () => {
    const name = nickname.trim();
    if (!name) {
      setError("Choose a nickname first.");
      return;
    }
    // Unlock audio inside the click, before any await: needed for the ringtone and
    // so later remote playback isn't blocked by the autoplay policy.
    ensureContext();
    void audioRef.current?.play().catch(() => {});
    setError(null);
    hangingUpRef.current = false;
    lastPlayErrorRef.current = null;
    setStatus("connecting");

    let res: Response;
    try {
      res = await fetch("/api/token", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ nickname: name }),
      });
    } catch {
      setError("Couldn't reach the switchboard. Is the app running?");
      setStatus("idle");
      return;
    }
    if (res.status === 503) {
      setStatus("unavailable");
      return;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.error ?? "Couldn't issue a line credential.");
      setStatus("idle");
      return;
    }
    const {
      livekitUrl,
      ingestToken,
      playoutToken,
      relayTest: rt,
      toneTest: tt,
      identity,
      operatorIdentity,
    } = await res.json();
    setRelayTest(Boolean(rt));
    setToneTest(Boolean(tt));

    // ingest: publish mic only. The caller token's canSubscribe=false enforces no
    // subscription server-side, so a modified client cannot reach the partner's raw track.
    const ingest = new Room();
    // playout: subscribe to the worker's cleaned track only (worker-enforced permissions).
    const playout = new Room();
    ingestRef.current = ingest;
    playoutRef.current = playout;

    let ownTrackLive = false;
    let ownTrackSeen = false;
    let operatorSeen = false;
    let lastHeartbeat = 0;

    const isPartner = (id: string) => id !== identity && id !== operatorIdentity && id.startsWith("caller-");
    // Present in the room is not enough: a crashed worker lingers until the server
    // times it out. The operator counts as alive only while heartbeats arrive.
    const operatorAlive = () =>
      Array.from(playout.remoteParticipants.values()).some((p) => p.identity === operatorIdentity) &&
      Date.now() - lastHeartbeat < HEARTBEAT_STALE_MS;

    // Single source of truth for the handset state.
    const evaluate = () => {
      if (hangingUpRef.current || playoutRef.current !== playout) return;
      const people = Array.from(playout.remoteParticipants.values());
      const operator = operatorAlive();
      const partner = people.some((p) => isPartner(p.identity));

      if (!operator) {
        setStatus(operatorSeen ? "reconnecting" : "connecting");
        if (operatorTimerRef.current === null) {
          operatorTimerRef.current = window.setTimeout(() => {
            operatorTimerRef.current = null;
            if (!operatorAlive()) void operatorUnavailable();
          }, OPERATOR_WAIT_MS);
        }
        return;
      }
      operatorSeen = true;
      clearOperatorTimer();
      if (!partner) setStatus("ringing");
      else if (ownTrackLive) setStatus("connected");
      else setStatus(ownTrackSeen ? "reconnecting" : "ringing");
    };

    playout.on(RoomEvent.TrackSubscribed, (track) => {
      if (track.kind !== Track.Kind.Audio) return;
      const el = audioRef.current;
      if (el) {
        track.attach(el);
        el.play().then(
          () => {
            lastPlayErrorRef.current = null;
          },
          (e: unknown) => {
            lastPlayErrorRef.current = e instanceof Error ? `${e.name}: ${e.message}` : String(e);
          },
        );
      }
      try {
        remoteMeterRef.current = remoteLevelMeter(track.mediaStreamTrack);
      } catch {
        remoteMeterRef.current = null;
      }
      ownTrackLive = true;
      ownTrackSeen = true;
      evaluate();
    });
    playout.on(RoomEvent.TrackUnsubscribed, () => {
      ownTrackLive = false;
      remoteMeterRef.current = null;
      evaluate();
    });
    playout.on(RoomEvent.AudioPlaybackStatusChanged, () => {
      setDiag((d) => ({ ...d, blocked: !playout.canPlaybackAudio }));
    });
    playout.on(RoomEvent.DataReceived, (_payload, participant, _kind, topic) => {
      if (topic === "operator" && participant?.identity === operatorIdentity) {
        lastHeartbeat = Date.now();
        evaluate();
      }
    });
    playout.on(RoomEvent.ParticipantConnected, evaluate);
    playout.on(RoomEvent.ParticipantDisconnected, evaluate);
    playout.on(RoomEvent.Reconnecting, () => setStatus("reconnecting"));
    playout.on(RoomEvent.Reconnected, evaluate);
    playout.on(RoomEvent.Disconnected, () => {
      if (!hangingUpRef.current) {
        hangingUpRef.current = true;
        clearOperatorTimer();
        stopRinging();
        setStatus("ended");
      }
    });

    try {
      await ingest.connect(livekitUrl, ingestToken);
      await playout.connect(livekitUrl, playoutToken);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't connect to the line.");
      hangingUpRef.current = true;
      await teardown();
      setStatus("idle");
      return;
    }

    try {
      await ingest.localParticipant.setMicrophoneEnabled(true);
    } catch {
      // microphone permission denied — usable end state (FR-8)
      setError("Microphone access was blocked. Allow it in your browser, then try again.");
      hangingUpRef.current = true;
      await teardown();
      setStatus("idle");
      return;
    }
    void refreshOutputs(); // device labels become available after mic permission

    // Re-check liveness every second so a silent worker crash is noticed.
    tickRef.current = window.setInterval(evaluate, 1000);
    evaluate();
  }, [nickname, teardown, operatorUnavailable, refreshOutputs]);

  const hangUp = useCallback(async () => {
    hangingUpRef.current = true;
    setStatus("ended");
    await teardown();
    // brief "call ended" beat, then return to idle
    window.setTimeout(() => setStatus("idle"), 1600);
  }, [teardown]);

  // cleanup on unmount
  useEffect(() => {
    return () => {
      hangingUpRef.current = true;
      void teardown();
    };
  }, [teardown]);

  const fmtTime = `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
  const onHook = status === "idle" || status === "ended" || status === "unavailable";

  return (
    <main className="stage">
      <section className="phone" aria-label="Anonymous phone line">
        <p className="brand">DeadLine</p>
        <p className="tagline">a warm, late-night line — names stay yours till the reveal</p>
        <p className="techtest" role="note">Technical test — identity redaction is not implemented.</p>
        {relayTest && (
          <p className="relaybanner" role="alert">
            ⚠ RELAY TEST — audio is unredacted (LIVEKIT_LOCAL_TEST_RELAY=1)
          </p>
        )}
        {toneTest && (
          <p className="relaybanner" role="alert">
            REMOTE TONE TEST — you should hear a steady tone; no caller audio is relayed
          </p>
        )}

        {/* audio sink for the worker's cleaned track */}
        <audio ref={audioRef} autoPlay className="sr-only" aria-hidden="true" />

        {status === "unavailable" && (
          <div className="status" role="status" aria-live="polite">
            <div className="state">Operator unavailable</div>
            <div className="meta">The line isn&apos;t staffed right now. Try again in a little while.</div>
          </div>
        )}

        {onHook ? (
          <>
            <div className="field">
              <label htmlFor="nick">Your nickname for this line</label>
              <input
                id="nick"
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                placeholder="e.g. Cedar"
                maxLength={24}
                autoComplete="off"
                disabled={status === "ended"}
              />
              <p className="nick-hint">Pick a different name than the other caller.</p>
            </div>
            <button className="btn" onClick={pickUp} disabled={status === "ended"}>
              {status === "ended" ? "Call ended" : status === "unavailable" ? "Try again" : "Pick up the handset"}
            </button>
          </>
        ) : (
          <>
            <div className="status" role="status" aria-live="polite">
              <div className="state">
                <span className="pulse" aria-hidden="true" />
                {status === "connecting" && "Connecting the line…"}
                {status === "ringing" && "Ringing… waiting for the other caller"}
                {status === "connected" && `Connected · ${fmtTime}`}
                {status === "reconnecting" && "Reconnecting — holding the line"}
              </div>
              {status === "connected" && <div className="meta">You hear only server-filtered audio.</div>}
              {status === "reconnecting" && <div className="meta">Audio is held. Raw audio is never sent.</div>}
            </div>
            {diag.blocked && (
              <button className="btn" onClick={enableCallSound}>
                Turn on call sound
              </button>
            )}
            <button className="btn danger" onClick={hangUp} disabled={status === "connecting"}>
              Hang up
            </button>
          </>
        )}

        {error && <p className="nick-hint" style={{ color: "var(--danger)" }}>{error}</p>}

        <section className="audiocheck" aria-label="Audio check">
          <p className="audiocheck-title">Audio check</p>
          <div className="audiocheck-row">
            <button className="btn ghost small" onClick={testSound}>
              Test sound
            </button>
            <span className="audiocheck-note" aria-live="polite">
              {tonePeak === null
                ? "Plays a short dial tone made in this browser."
                : tonePeak > 0.01
                  ? "Tone sent to your output. Did you hear it?"
                  : "Tone produced no output signal."}
            </span>
          </div>
          <div className="audiocheck-row">
            <label htmlFor="ringer">
              <input id="ringer" type="checkbox" checked={ringerOn} onChange={(e) => setRingerOn(e.target.checked)} />{" "}
              Ringer sound
            </label>
          </div>
          <div className="audiocheck-row">
            <label htmlFor="out">Output</label>
            <select
              id="out"
              value={outputId}
              onChange={(e) => void chooseOutput(e.target.value)}
              disabled={!sinkSupported}
            >
              <option value="default">System default</option>
              {outputs
                .filter((d) => d.deviceId !== "default" && d.deviceId !== "")
                .map((d, i) => (
                  <option key={d.deviceId} value={d.deviceId}>
                    {d.label || `Output ${i + 1}`}
                  </option>
                ))}
            </select>
          </div>
          {!sinkSupported && <p className="audiocheck-note">This browser plays through its default output only.</p>}
          <dl className="audiocheck-grid">
            <dt>Sound engine</dt>
            <dd data-testid="ctx-state">{ctxState}</dd>
            <dt>Call track</dt>
            <dd data-testid="remote-element">
              {diag.element}
              {diag.track && (diag.advancing ? " · advancing" : " · not advancing")}
            </dd>
            <dt>Playback</dt>
            <dd data-testid="remote-blocked">{diag.blocked ? "blocked by browser" : "allowed"}</dd>
            <dt>Incoming level</dt>
            <dd>
              <span className="meter" aria-hidden="true">
                <span style={{ width: pct(diag.level) }} />
              </span>{" "}
              <span data-testid="remote-level">{diag.level.toFixed(3)}</span>
            </dd>
          </dl>
          {diag.lastPlayError && <p className="audiocheck-note">Last play error: {diag.lastPlayError}</p>}
          <p className="audiocheck-note">
            Incoming level shows audio received from the line, not that you heard it.
          </p>
        </section>

        <p className="note">
          This technical test relays your voice through a server worker. No names, photos, or
          directory are shared. Calls end cleanly on hang-up.
        </p>
      </section>
    </main>
  );
}
