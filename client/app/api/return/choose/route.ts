import { NextResponse } from "next/server";
import { handle, reply } from "@/lib/returnApi";
import { choose } from "@/lib/returnStore";

/**
 * Confirm a choice (final). The reply is built from this caller's own half and the schedule
 * only, so every Yes gets identical instructions (spec FR-R3).
 */
export async function POST(req: Request) {
  return handle(req, async (callerId) => {
    const { choice } = (await req.json().catch(() => ({}))) as { choice?: unknown };
    if (choice !== "yes" && choice !== "no") return NextResponse.json({ error: "choice must be yes or no" }, { status: 400 });
    return reply(await choose(callerId, choice));
  });
}
