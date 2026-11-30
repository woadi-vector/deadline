"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { LocalAudioTrack, RemoteAudioTrack, Room, RoomEvent, Track } from "livekit-client";

import {
  contextState,
  ensureContext,
  outputLevel,
  playTestTone,
  remoteLevelMeter,
  setToneSink,
  startRinging,
  stopRinging,
  trackLevelMeter,
} from "@/lib/phoneAudio";
import {
  closedMessage,
  removeLine,
  resolveActive,
  returnPost,
  saveLine,
  setActive,
  updateLine,
  type Line,
} from "@/lib/returnMemory";
import ReturnPanel, { type Demo } from "./ReturnPanel";

/** Token reply shared by a first call (/api/token) and a return call (/api/return/answer). */
type CallTokens = {
  livekitUrl: string;
  ingestToken: string;
  playoutToken: string;
  relayTest?: boolean;
  toneTest?: boolean;
  identity: string;
  operatorIdentity: string;
};

const SEEN_MS = 4000; // first-call heartbeat; the server checks co-presence itself
const IN_CALL_STATUS_MS = 4000; // return call: keep presence and notice the partner hanging up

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
  // capture/upload side (this window's microphone)
  mic: string;
  micLevel: number;
  sentPerSec: number | null;
  // download side (the line, carrying the other caller)
  recvPerSec: number | null;
};

const EMPTY_DIAG: RemoteDiag = {
  track: false,
  element: "no track",
  advancing: false,
  blocked: false,
  level: 0,
  lastPlayError: null,
  mic: "off",
  micLevel: 0,
  sentPerSec: null,
  recvPerSec: null,
};

const SILENT = 0.003; // RMS below this is treated as silence

/** First stage where sound stops, for this window. Signal only, not audibility. */
function stageVerdict(d: RemoteDiag): { mic: string; line: string } {
  let mic: string;
  if (d.mic !== "live") mic = `Your mic isn't capturing (${d.mic}).`;
  else if (d.micLevel < SILENT) mic = "Your mic is on but silent. Speak, or check the input device.";
  else if (d.sentPerSec === 0) mic = "Your mic hears you, but nothing is being sent.";
  else if (d.sentPerSec === null) mic = "Your mic hears you; send stats not available yet.";
  else mic = "Your mic hears you and audio is being sent.";

  let line: string;
  if (!d.track) line = "No call track from the line yet.";
  else if (d.recvPerSec === 0) line = "Nothing is arriving from the line.";
  else if (d.level < SILENT) line = "The line is arriving but silent (held, or the other caller is quiet).";
  else if (d.blocked) line = "Sound is arriving but the browser is blocking playback.";
  else if (!d.advancing) line = "Sound is arriving but isn't playing.";
  else line = "Sound is arriving and playing.";
  return { mic, line };
}

const pct = (v: number) => `${Math.min(100, Math.round(v * 300))}%`;

export default function Home() {
  const [nickname, setNickname] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [seconds, setSeconds] = useState(0);
  const [relayTest, setRelayTest] = useState(false);
  const [toneTest, setToneTest] = useState(false);
  // Listener-only mode for one-machine tests: stop sending this window's microphone.
  const [micMuted, setMicMuted] = useState(false);
  const [ringerOn, setRingerOn] = useState(true);
  const [outputs, setOutputs] = useState<MediaDeviceInfo[]>([]);
  const [outputId, setOutputId] = useState("default");
  const [sinkSupported, setSinkSupported] = useState(true);
  const [tonePeak, setTonePeak] = useState<number | null>(null);
  const [ctxState, setCtxState] = useState("not created");
  const [diag, setDiag] = useState<RemoteDiag>(EMPTY_DIAG);
  // Return call: this tab's own line (from browser memory), or a choice of lines when one
  // browser profile holds more than one caller (spec requirements §8, same-profile note).
  const [activeLine, setActiveLine] = useState<Line | null>(null);
  const [lineChoices, setLineChoices] = useState<Line[]>([]);
  const [demo, setDemo] = useState<Demo>({ enabled: false, offsetMs: 0 });
  const callModeRef = useRef<"first" | "return">("first");
  const activeLineRef = useRef<Line | null>(null);

  const ingestRef = useRef<Room | null>(null);
  const playoutRef = useRef<Room | null>(null);
  const audioRef = useRef<SinkAudio | null>(null);
  const operatorTimerRef = useRef<number | null>(null);
  const tickRef = useRef<number | null>(null);
  const hangingUpRef = useRef(false);
  const remoteMeterRef = useRef<(() => number) | null>(null);
  const micMeterRef = useRef<(() => number) | null>(null);
  const micTrackRef = useRef<LocalAudioTrack | null>(null);
  const remoteTrackRef = useRef<{ getReceiverStats?: RemoteAudioTrack["getReceiverStats"] } | null>(null);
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

  // Stage-by-stage diagnostics, sampled while a call is up: mic capture -> sending ->
  // receiving -> incoming level -> element playback. Signal only, never audio content.
  useEffect(() => {
    if (status === "idle" || status === "ended" || status === "unavailable") return;
    let peak = 0;
    let micPeak = 0;
    let lastTime = -1;
    let n = 0;
    let lastSent: number | null = null;
    let lastRecv: number | null = null;
    let lastStatsAt = performance.now();
    const id = window.setInterval(() => {
      const el = audioRef.current;
      // Sample every 50 ms and keep the peak over each one-second window, so short or
      // intermittent sounds (speech with gaps, a beep) aren't missed between samples.
      peak = Math.max(peak, remoteMeterRef.current ? remoteMeterRef.current() : 0);
      micPeak = Math.max(micPeak, micMeterRef.current ? micMeterRef.current() : 0);
      n += 1;
      if (n % 20 !== 0) return; // update the panel once a second
      const windowPeak = peak;
      const windowMicPeak = micPeak;
      peak = 0;
      micPeak = 0;
      const ct = el ? el.currentTime : 0;
      const advancing = !!el && !el.paused && ct > lastTime + 0.2;
      lastTime = ct;
      setCtxState(contextState());

      const micTrack = micTrackRef.current;
      const mst = micTrack?.mediaStreamTrack;
      const mic = !micTrack || !mst ? "off" : mst.readyState === "ended" ? "ended"
        : micTrack.isMuted || !mst.enabled || mst.muted ? "muted" : "live";
      const now = performance.now();
      const secs = Math.max(0.25, (now - lastStatsAt) / 1000);
      lastStatsAt = now;
      void (async () => {
        let sentPerSec: number | null = null;
        let recvPerSec: number | null = null;
        try {
          const s = await micTrack?.getSenderStats();
          if (s?.packetsSent !== undefined) {
            if (lastSent !== null) sentPerSec = Math.max(0, (s.packetsSent - lastSent) / secs);
            lastSent = s.packetsSent;
          }
        } catch {
          /* stats unavailable */
        }
        try {
          // This SDK's receiver stats report bytesReceived (not packetsReceived).
          const r = await remoteTrackRef.current?.getReceiverStats?.();
          if (r?.bytesReceived !== undefined) {
            if (lastRecv !== null) recvPerSec = Math.max(0, (r.bytesReceived - lastRecv) / secs);
            lastRecv = r.bytesReceived;
          }
        } catch {
          /* stats unavailable */
        }
        setDiag({
          track: !!(el && el.srcObject),
          element: !el?.srcObject ? "no track" : el.paused ? "paused" : "playing",
          advancing,
          blocked: !!playoutRef.current && !playoutRef.current.canPlaybackAudio,
          level: windowPeak,
          lastPlayError: lastPlayErrorRef.current,
          mic,
          micLevel: windowMicPeak,
          sentPerSec,
          recvPerSec,
        });
      })();
    }, 50);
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
    (window as unknown as { __deadlineAudio?: object }).__deadlineAudio = {
      outputLevel,
      contextState,
      // Transport stats only (packet counters), never audio data.
      receiverStats: async () => {
        const r = remoteTrackRef.current;
        if (!r) return { track: false };
        const s = await r.getReceiverStats?.();
        return { track: true, hasFn: typeof r.getReceiverStats === "function", stats: s ?? null };
      },
    };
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
    micMeterRef.current = null;
    micTrackRef.current = null;
    setMicMuted(false);
    remoteTrackRef.current = null;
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
    // Tell the server this line's worker is gone, so a new caller hears "Operator unavailable"
    // rather than "line busy" while this call's slot is still held. Message only; frees nothing.
    const line = activeLineRef.current;
    if (line) void returnPost("/api/call/operator-lost", line.lineKey).catch(() => undefined);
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

  /** Join the two rooms with issued tokens. Same path for a first call and a return call. */
  const connectCall = useCallback(async (tokens: CallTokens) => {
    const { livekitUrl, ingestToken, playoutToken, relayTest: rt, toneTest: tt, identity, operatorIdentity } = tokens;
    setError(null);
    hangingUpRef.current = false;
    lastPlayErrorRef.current = null;
    setStatus("connecting");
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
      // Duck-typed: the subscribed track object isn't reliably an instanceof the exported class.
      remoteTrackRef.current =
        typeof (track as unknown as Partial<RemoteAudioTrack>).getReceiverStats === "function"
          ? (track as RemoteAudioTrack)
          : null;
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
      remoteTrackRef.current = null;
      evaluate();
    });
    playout.on(RoomEvent.AudioPlaybackStatusChanged, () => {
      setDiag((d) => ({ ...d, blocked: !playout.canPlaybackAudio }));
    });
    playout.on(RoomEvent.DataReceived, (payload, participant, _kind, topic) => {
      if (topic === "operator" && participant?.identity === operatorIdentity) {
        lastHeartbeat = Date.now();
        try {
          // The worker flags when audio is effectively unredacted (relay mode or mock STT).
          const hb = JSON.parse(new TextDecoder().decode(payload)) as { unredacted?: boolean };
          if (hb.unredacted) setRelayTest(true);
        } catch {
          /* older worker: plain heartbeat */
        }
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

    // Capture-side diagnostics: meter this window's own published microphone.
    const micPub = ingest.localParticipant.getTrackPublication(Track.Source.Microphone);
    const micTrack =
      micPub?.track && typeof (micPub.track as unknown as Partial<LocalAudioTrack>).getSenderStats === "function"
        ? (micPub.track as LocalAudioTrack)
        : null;
    micTrackRef.current = micTrack;
    try {
      micMeterRef.current = micTrack ? trackLevelMeter(micTrack.mediaStreamTrack) : null;
    } catch {
      micMeterRef.current = null;
    }

    // Re-check liveness every second so a silent worker crash is noticed.
    tickRef.current = window.setInterval(evaluate, 1000);
    evaluate();
  }, [teardown, operatorUnavailable, refreshOutputs]);

  const selectLine = useCallback((line: Line | null) => {
    activeLineRef.current = line;
    setActiveLine(line);
    setActive(line?.lineKey ?? null);
  }, []);

  /** First call: get tokens (and this caller's line key), then connect. */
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
    if (res.status === 409) {
      setError("The line is busy right now. Try again in a few minutes.");
      setStatus("idle");
      return;
    }
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      setError(body.error ?? "Couldn't issue a line credential.");
      setStatus("idle");
      return;
    }
    const body = (await res.json()) as CallTokens & { lineKey?: string; callId?: string };
    callModeRef.current = "first";
    if (body.lineKey && body.callId) {
      selectLine(saveLine({ lineKey: body.lineKey, nickname: name, callId: body.callId, phase: "first", savedAt: 0 }));
    } else {
      selectLine(null); // return store unavailable: the first call works without a return offer
    }
    await connectCall(body);
  }, [nickname, connectCall, selectLine]);

  /** First call over (hang-up or refresh): ask for this caller's return offer. */
  const finishFirstCall = useCallback(
    async (line: Line) => {
      if (!line.callId) return;
      try {
        const res = await returnPost("/api/call/ended", line.lineKey, { callId: line.callId });
        const r = res.ok ? ((await res.json()) as { view: string }) : { view: "closed" };
        if (r.view === "choose") selectLine(updateLine(line.lineKey, { phase: "return", callId: undefined }));
        else {
          removeLine(line.lineKey); // no server-confirmed two-person call: nothing to offer
          selectLine(null);
        }
      } catch {
        /* offline: the server notices the absence and the next load asks again */
      }
    },
    [selectLine],
  );

  /** Answer the return ring (or rejoin the return call after a refresh). */
  const answerReturn = useCallback(
    async (line: Line) => {
      ensureContext();
      void audioRef.current?.play().catch(() => {});
      const res = await returnPost("/api/return/answer", line.lineKey, { nickname: line.nickname });
      if (res.status === 503) {
        setError("The operator isn't on the line yet. Your place is kept.");
        return;
      }
      if (!res.ok) return; // the ring ended; the panel shows the outcome
      callModeRef.current = "return";
      setNickname(line.nickname);
      await connectCall((await res.json()) as CallTokens);
    },
    [connectCall],
  );

  const toggleMic = useCallback(async () => {
    const track = micTrackRef.current;
    if (!track) return;
    try {
      if (track.isMuted) {
        await track.unmute();
        setMicMuted(false);
      } else {
        await track.mute();
        setMicMuted(true);
      }
    } catch {
      setError("Couldn't change the microphone. Try again.");
    }
  }, []);

  /** After a return call (or a ring this caller answered) ends: record the caller's own outcome. */
  const finishReturnCall = useCallback(
    async (line: Line, notifyServer: boolean) => {
      if (notifyServer) await returnPost("/api/return/hangup", line.lineKey).catch(() => undefined);
      const cur = updateLine(line.lineKey, {}) ?? line;
      const { done } = closedMessage(cur, Number.POSITIVE_INFINITY);
      selectLine(updateLine(line.lineKey, { done }));
      callModeRef.current = "first";
    },
    [selectLine],
  );

  const hangUp = useCallback(async () => {
    hangingUpRef.current = true;
    setStatus("ended");
    await teardown();
    const line = activeLineRef.current;
    if (line && callModeRef.current === "return") await finishReturnCall(line, true);
    else if (line && line.phase === "first") await finishFirstCall(line);
    // brief "call ended" beat, then return to idle
    window.setTimeout(() => setStatus("idle"), 1600);
  }, [teardown, finishFirstCall, finishReturnCall]);

  // First call heartbeat: lets the server observe both callers connected together (FR-R1).
  useEffect(() => {
    const line = activeLine;
    if (callModeRef.current !== "first" || !line?.callId || line.phase !== "first") return;
    if (status !== "ringing" && status !== "connected" && status !== "reconnecting") return;
    const beat = () => void returnPost("/api/call/seen", line.lineKey, { callId: line.callId }).catch(() => undefined);
    beat();
    const id = window.setInterval(beat, SEEN_MS);
    return () => window.clearInterval(id);
  }, [status, activeLine]);

  // Return call in progress: mark it reached, keep presence, notice the partner hanging up.
  useEffect(() => {
    const line = activeLine;
    if (callModeRef.current !== "return" || !line) return;
    if (status === "connected" && !line.reachedCall) selectLine(updateLine(line.lineKey, { reachedCall: true }));
    if (status !== "ringing" && status !== "connected" && status !== "reconnecting") return;
    const id = window.setInterval(async () => {
      try {
        const res = await returnPost("/api/return/status", line.lineKey);
        if (!res.ok) return;
        const r = (await res.json()) as { view: string };
        if (r.view === "closed" && !hangingUpRef.current) {
          hangingUpRef.current = true; // the other caller hung up: the return call is over
          setStatus("ended");
          await teardown();
          await finishReturnCall(line, false);
          window.setTimeout(() => setStatus("idle"), 1600);
        }
      } catch {
        /* keep trying */
      }
    }, IN_CALL_STATUS_MS);
    return () => window.clearInterval(id);
  }, [status, activeLine, selectLine, teardown, finishReturnCall]);

  // On load: restore this tab's own line. A refresh during a first call counts as its hang-up.
  useEffect(() => {
    const { line, choices } = resolveActive();
    if (line?.phase === "first") void finishFirstCall(line);
    else if (line) selectLine(line);
    else setLineChoices(choices);
    void fetch("/api/demo/clock", { method: "POST" })
      .then((r) => (r.ok ? r.json() : null))
      .then((c) => c && setDemo(c.demo))
      .catch(() => undefined);
  }, [finishFirstCall, selectLine]);

  const resetDemo = useCallback(async () => {
    const r = await fetch("/api/demo/reset", { method: "POST" }).catch(() => null);
    if (r?.ok) setDemo((await r.json()).demo);
  }, []);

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
        <p className="tagline">Talk before you trade profiles.</p>
        <p className="techtest" role="note">
          Technical test — redaction is experimental and can miss things. Use only fictional details.
        </p>
        {relayTest && (
          <p className="relaybanner" role="alert">
            ⚠ RELAY TEST — audio is unredacted
          </p>
        )}
        {toneTest && (
          <p className="relaybanner" role="alert">
            REMOTE TONE TEST — you should hear a steady tone; no caller audio is relayed
          </p>
        )}
        {demo.enabled && demo.offsetMs > 0 && (
          <p className="demobanner" role="alert" data-testid="demo-banner">
            DEMO CLOCK +{Math.floor(demo.offsetMs / 3_600_000)} h {Math.floor((demo.offsetMs % 3_600_000) / 60_000)} m — not
            real time{" "}
            <button className="btn ghost small demoreset" onClick={() => void resetDemo()}>
              Reset demo clock
            </button>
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

        {onHook && activeLine?.phase === "return" && status !== "ended" ? (
          <ReturnPanel
            key={`${activeLine.lineKey}:${activeLine.done ?? ""}`}
            line={activeLine}
            ringerOn={ringerOn}
            onAnswer={answerReturn}
            onDemo={setDemo}
            onFinished={() => {
              removeLine(activeLine.lineKey);
              selectLine(null);
              setLineChoices([]);
            }}
          />
        ) : onHook && !activeLine && lineChoices.length > 1 ? (
          <div className="status" data-testid="line-picker">
            <div className="state">Which caller are you?</div>
            <p className="meta">This browser holds more than one line.</p>
            {lineChoices.map((l) => (
              <button key={l.lineKey} className="btn ghost small" onClick={() => selectLine(l)}>
                {l.nickname}
              </button>
            ))}
            <button className="btn ghost small" onClick={() => setLineChoices([])}>
              A new caller
            </button>
          </div>
        ) : onHook ? (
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
            {status !== "connecting" && (
              <button
                className="btn ghost small"
                onClick={() => void toggleMic()}
                aria-pressed={micMuted}
                data-testid="mic-toggle"
              >
                {micMuted ? "Unmute my mic" : "Mute my mic"}
              </button>
            )}
            <button className="btn danger" onClick={hangUp} disabled={status === "connecting"}>
              Hang up
            </button>
          </>
        )}

        {error && <p className="nick-hint" style={{ color: "var(--danger)" }}>{error}</p>}

        <details className="audiocheck" data-testid="audiocheck">
          <summary className="audiocheck-title">Audio check</summary>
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
          {!onHook && (
            <div className="audiocheck-verdict" aria-live="polite">
              <p data-testid="verdict-mic">Sending: {stageVerdict(diag).mic}</p>
              <p data-testid="verdict-line">Hearing: {stageVerdict(diag).line}</p>
            </div>
          )}
          <dl className="audiocheck-grid">
            <dt>Sound engine</dt>
            <dd data-testid="ctx-state">{ctxState}</dd>
            <dt>Your mic</dt>
            <dd>
              <span data-testid="mic-state">{diag.mic}</span>{" "}
              <span className="meter" aria-hidden="true">
                <span style={{ width: pct(diag.micLevel) }} />
              </span>{" "}
              <span data-testid="mic-level">{diag.micLevel.toFixed(3)}</span>
            </dd>
            <dt>Sending</dt>
            <dd data-testid="sent-rate">
              {diag.sentPerSec === null ? "—" : `${Math.round(diag.sentPerSec)} packets/s`}
            </dd>
            <dt>Receiving</dt>
            <dd data-testid="recv-rate">
              {diag.recvPerSec === null ? "—" : `${(diag.recvPerSec / 1000).toFixed(1)} kB/s`}
            </dd>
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
            &ldquo;Sending&rdquo; covers this window&apos;s microphone. &ldquo;Hearing&rdquo; covers the other
            caller&apos;s audio arriving here. Levels show signal, not that you heard it.
          </p>
        </details>

        <p className="note">
          This technical test relays your voice through a server worker. No names, photos, or
          directory are shared. Calls end cleanly on hang-up.
        </p>
      </section>
    </main>
  );
}
