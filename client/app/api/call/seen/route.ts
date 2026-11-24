import { NextResponse } from "next/server";
import { allInPlayout } from "@/lib/livekit";
import { handle } from "@/lib/returnApi";
import { callSeen } from "@/lib/returnStore";

/** First-call heartbeat. The server checks LiveKit itself for co-presence (spec FR-R1). */
export async function POST(req: Request) {
  return handle(req, async (callerId) => {
    const { callId } = (await req.json().catch(() => ({}))) as { callId?: unknown };
    if (typeof callId !== "string") return NextResponse.json({ ok: false }, { status: 400 });
    const ok = await callSeen(callerId, callId, allInPlayout);
    return NextResponse.json({ ok });
  });
}
