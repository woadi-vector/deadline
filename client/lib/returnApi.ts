import { NextResponse } from "next/server";
import { CLOSED, type View } from "./returnLogic";
import { StoreError, callerFromRequest, type Clocks } from "./returnStore";

/** Every return reply: the view, the line clock, and the demo state (spec design §5). */
export function reply(v: View & { clocks: Clocks }) {
  const { clocks, ...view } = v;
  return NextResponse.json({ ...view, lineNow: clocks.lineNow, demo: clocks.demo });
}

/** Wrap a return route: require a line key; map a broken store to 503 (fail closed). */
export async function handle(
  req: Request,
  fn: (callerId: string) => Promise<Response>,
): Promise<Response> {
  const callerId = callerFromRequest(req);
  // No key behaves like an unknown key: the same closed view, never an error that differs.
  if (!callerId) return NextResponse.json({ ...CLOSED, lineNow: Date.now(), demo: { enabled: false, offsetMs: 0 } });
  try {
    return await fn(callerId);
  } catch (e) {
    if (e instanceof StoreError) return NextResponse.json({ error: "return_unavailable" }, { status: 503 });
    throw e;
  }
}
