import { NextResponse } from "next/server";
import { StoreError, currentClocks } from "@/lib/returnStore";

/** The line clock and demo state, for the banner on every page (no caller data). */
export async function POST() {
  try {
    const c = await currentClocks();
    return NextResponse.json({ lineNow: c.lineNow, demo: c.demo });
  } catch (e) {
    if (e instanceof StoreError) return NextResponse.json({ lineNow: Date.now(), demo: { enabled: false, offsetMs: 0 } });
    throw e;
  }
}
