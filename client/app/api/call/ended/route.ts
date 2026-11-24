import { NextResponse } from "next/server";
import { handle, reply } from "@/lib/returnApi";
import { callEnded } from "@/lib/returnStore";

/** First-call hang-up. Replies with this caller's return view ("choose" or "closed"). */
export async function POST(req: Request) {
  return handle(req, async (callerId) => {
    const { callId } = (await req.json().catch(() => ({}))) as { callId?: unknown };
    if (typeof callId !== "string") return NextResponse.json({ error: "callId required" }, { status: 400 });
    return reply(await callEnded(callerId, callId));
  });
}
