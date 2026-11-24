import { NextResponse } from "next/server";
import { handle } from "@/lib/returnApi";
import { demoAdvance, demoEnabled } from "@/lib/returnStore";

/**
 * DEMO ONLY (DEMO_CONTROLS=1): move the server's demo clock so this caller's arrival window
 * opens now. Changes no rule: both must still have chosen Yes and be present to ring.
 */
export async function POST(req: Request) {
  if (!demoEnabled()) return new NextResponse(null, { status: 404 });
  return handle(req, async (callerId) => {
    const c = await demoAdvance(callerId);
    if (!c) return NextResponse.json({ error: "not_available" }, { status: 409 });
    return NextResponse.json({ lineNow: c.lineNow, demo: c.demo });
  });
}
