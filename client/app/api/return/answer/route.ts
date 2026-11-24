import { NextResponse } from "next/server";
import { callerTokens, operatorPresent } from "@/lib/livekit";
import { handle } from "@/lib/returnApi";
import { answerRing } from "@/lib/returnStore";

/**
 * Answer the ring, or rejoin an ongoing return call after a refresh. Issues milestone-1
 * tokens with identical grants, only while the relay worker is present (spec FR-R9).
 * The display name comes from the caller's own browser and is not stored.
 */
export async function POST(req: Request) {
  return handle(req, async (callerId) => {
    const { nickname } = (await req.json().catch(() => ({}))) as { nickname?: unknown };
    const name = typeof nickname === "string" && nickname.trim() ? nickname.trim().slice(0, 24) : "caller";
    const livekitUrl = process.env.NEXT_PUBLIC_LIVEKIT_URL;
    if (!livekitUrl) return NextResponse.json({ error: "NEXT_PUBLIC_LIVEKIT_URL not configured" }, { status: 500 });
    if (!(await operatorPresent())) return NextResponse.json({ error: "operator_unavailable" }, { status: 503 });
    if (!(await answerRing(callerId))) return NextResponse.json({ error: "not_ringing" }, { status: 403 });
    const tokens = await callerTokens(name);
    return NextResponse.json({
      livekitUrl,
      relayTest: process.env.LIVEKIT_LOCAL_TEST_RELAY === "1",
      toneTest: process.env.REMOTE_TONE_TEST === "1",
      ...tokens,
    });
  });
}
