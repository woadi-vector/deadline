import { NextResponse } from "next/server";
import { handle } from "@/lib/returnApi";
import { hangupReturn } from "@/lib/returnStore";

/** End of the return call: the opportunity is over, so the record is deleted (spec NFR-R2). */
export async function POST(req: Request) {
  return handle(req, async (callerId) => {
    await hangupReturn(callerId);
    return NextResponse.json({ view: "closed" });
  });
}
