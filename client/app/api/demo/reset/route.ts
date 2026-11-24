import { NextResponse } from "next/server";
import { StoreError, demoEnabled, demoReset } from "@/lib/returnStore";

/** DEMO ONLY (DEMO_CONTROLS=1): put the demo clock back to real time. */
export async function POST() {
  if (!demoEnabled()) return new NextResponse(null, { status: 404 });
  try {
    const c = await demoReset();
    return NextResponse.json({ lineNow: c.lineNow, demo: c.demo });
  } catch (e) {
    if (e instanceof StoreError) return NextResponse.json({ error: "return_unavailable" }, { status: 503 });
    throw e;
  }
}
