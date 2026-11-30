import { randomUUID } from "node:crypto";

import { AccessToken, RoomServiceClient, type VideoGrant } from "livekit-server-sdk";

/**
 * Token minting for the two-room anonymous call (server side only).
 *
 * Isolation rests on token grants (JWT-signed, unforgeable), NOT on caller-controlled
 * publisher permissions:
 *   - Ingest room:  caller canPublish=true, canSubscribe=false
 *   - Playout room: caller canPublish=false, canSubscribe=true
 * See .kiro/specs/anonymous-call/design.md section 3.
 */

const TTL_SECONDS = 60 * 60; // 1 hour (short, expiring credential)

export const INGEST_ROOM = process.env.LIVEKIT_INGEST_ROOM ?? "deadline-ingest";
export const PLAYOUT_ROOM = process.env.LIVEKIT_PLAYOUT_ROOM ?? "deadline-playout";
/** Identity the relay worker uses in both rooms (must match worker/tokens.py). */
export const OPERATOR_IDENTITY = process.env.LIVEKIT_OPERATOR_IDENTITY ?? "relay";

function getCredentials() {
  const apiKey = process.env.LIVEKIT_API_KEY;
  const apiSecret = process.env.LIVEKIT_API_SECRET;
  if (!apiKey || !apiSecret) {
    throw new Error("Missing LIVEKIT_API_KEY / LIVEKIT_API_SECRET (server env)");
  }
  return { apiKey, apiSecret };
}

async function mint(room: string, grant: VideoGrant, identity: string, name?: string) {
  const { apiKey, apiSecret } = getCredentials();
  const token = new AccessToken(apiKey, apiSecret, { identity, ttl: TTL_SECONDS });
  if (name) token.name = name;
  token.addGrant({ room, roomJoin: true, ...grant });
  return token.toJwt();
}

export function slugify(nickname: string): string {
  return nickname.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "anon";
}

/**
 * Is the relay worker present in the playout room? Uses the server API (admin
 * credentials stay on the server). A missing room means no operator.
 */
export async function operatorPresent(): Promise<boolean> {
  return (await operatorJoinedAt()) !== null;
}
/**
 * When the relay worker joined the playout room (epoch ms), or null if it isn't listed.
 * A crashed worker stays listed until the server times it out; a restarted worker has a
 * newer join time, which is how a stale "operator lost" report is told apart from a new worker.
 */
export async function operatorJoinedAt(): Promise<number | null> {
  const wsUrl = process.env.NEXT_PUBLIC_LIVEKIT_URL;
  if (!wsUrl) return null;
  const { apiKey, apiSecret } = getCredentials();
  const host = wsUrl.replace(/^ws(s?):\/\//, "http$1://");
  try {
    const svc = new RoomServiceClient(host, apiKey, apiSecret);
    const participants = await svc.listParticipants(PLAYOUT_ROOM);
    const op = participants.find((p) => p.identity === OPERATOR_IDENTITY);
    if (!op) return null;
    const ms = Number(op.joinedAtMs ?? BigInt(0));
    return ms > 0 ? ms : Number(op.joinedAt ?? BigInt(0)) * 1000;
  } catch {
    return null;
  }
}

/**
 * Are all of these caller identities in the playout room at the same time? The server's own
 * observation; a client's claim never counts (return-call spec FR-R1).
 */
export async function allInPlayout(identities: string[]): Promise<boolean> {
  const wsUrl = process.env.NEXT_PUBLIC_LIVEKIT_URL;
  if (!wsUrl || identities.length === 0) return false;
  const { apiKey, apiSecret } = getCredentials();
  const host = wsUrl.replace(/^ws(s?):\/\//, "http$1://");
  try {
    const svc = new RoomServiceClient(host, apiKey, apiSecret);
    const present = new Set((await svc.listParticipants(PLAYOUT_ROOM)).map((p) => p.identity));
    return identities.every((id) => present.has(id));
  } catch {
    return false;
  }
}

export type CallerTokens = {
  identity: string;
  nickname: string;
  operatorIdentity: string;
  ingestRoom: string;
  playoutRoom: string;
  ingestToken: string;
  playoutToken: string;
};

export async function callerTokens(nickname: string): Promise<CallerTokens> {
  // Unique per pick-up: identical nicknames must never share an identity
  // (LiveKit disconnects the older participant when identities collide).
  const identity = `caller-${slugify(nickname)}-${randomUUID().slice(0, 8)}`;
  const [ingestToken, playoutToken] = await Promise.all([
    mint(INGEST_ROOM, { canPublish: true, canSubscribe: false, canPublishData: false }, identity, nickname),
    mint(PLAYOUT_ROOM, { canPublish: false, canSubscribe: true, canPublishData: false }, identity, nickname),
  ]);
  return {
    identity,
    nickname,
    operatorIdentity: OPERATOR_IDENTITY,
    ingestRoom: INGEST_ROOM,
    playoutRoom: PLAYOUT_ROOM,
    ingestToken,
    playoutToken,
  };
}
