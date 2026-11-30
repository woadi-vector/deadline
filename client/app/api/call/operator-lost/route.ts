import { NextResponse } from "next/server";
import { handle } from "@/lib/returnApi";
import { reportOperatorLost } from "@/lib/returnStore";
/**
 * A line holder's page saw the worker heartbeat stop. Only changes the message a new caller
 * gets on an occupied line ("Operator unavailable" instead of "line busy"); it grants nothing
 * and frees no slot, so a false report can't open the line or reach any audio.
 */
export async function POST(req: Request) {
  return handle(req, async (callerId) => NextResponse.json({ ok: await reportOperatorLost(callerId) }));
}
