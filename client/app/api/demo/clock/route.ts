import { NextResponse } from "next/server";
import { StoreError, currentClocks, demoEnabled } from "@/lib/returnStore";

/**
 * DEMO ONLY (DEMO_CONTROLS=1): the line clock and demo state for the banner (no caller data).
 * Like every demo endpoint, it returns 404 when the demo is off (spec FR-R11).
 */
export async function POST() {
  if (!demoEnabled()) return new NextResponse(null, { status: 404 });
  try {
    const c = await currentClocks();
    return NextResponse.json({ lineNow: c.lineNow, demo: c.demo });
  } catch (e) {
    if (e instanceof StoreError) return NextResponse.json({ lineNow: Date.now(), demo: { enabled: true, offsetMs: 0 } });
    throw e;
  }
}
