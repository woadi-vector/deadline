import { NextResponse, type NextRequest } from "next/server";
import { callerTokens, operatorJoinedAt } from "@/lib/livekit";
import { StoreError, joinLine, newLineKey } from "@/lib/returnStore";

export async function POST(req: NextRequest) {
  let nickname: unknown;
  try {
    ({ nickname } = await req.json());
  } catch {
    return NextResponse.json({ error: "invalid JSON body" }, { status: 400 });
  }
  if (typeof nickname !== "string" || nickname.trim().length === 0 || nickname.trim().length > 24) {
    return NextResponse.json({ error: "nickname required (1-24 chars)" }, { status: 400 });
  }
  const livekitUrl = process.env.NEXT_PUBLIC_LIVEKIT_URL;
  if (!livekitUrl) {
    return NextResponse.json({ error: "NEXT_PUBLIC_LIVEKIT_URL not configured" }, { status: 500 });
  }
  try {
    // No relay worker means no filtered audio: don't issue credentials to ring forever.
    const operatorSince = await operatorJoinedAt();
    if (operatorSince === null) {
      return NextResponse.json({ error: "operator_unavailable" }, { status: 503 });
    }
    const tokens = await callerTokens(nickname.trim());
    // Single line: one pair at a time (return-call spec FR-R1, Q5). The line key is this
    // caller's only credential for a return call; the server keeps just its hash.
    const { lineKey, callerId } = newLineKey();
    let joined;
    try {
      joined = await joinLine(callerId, tokens.identity, operatorSince);
    } catch (e) {
      if (!(e instanceof StoreError)) throw e;
      joined = null; // return store unavailable: the first call still works, without a return offer
    }
    // A crashed worker can leave its call holding the line; say what is actually wrong.
    if (joined === "operator_lost") {
      return NextResponse.json({ error: "operator_unavailable" }, { status: 503 });
    }
    if (joined === "busy") {
      return NextResponse.json({ error: "line_busy" }, { status: 409 });
    }
    const relayTest = process.env.LIVEKIT_LOCAL_TEST_RELAY === "1";
    const toneTest = process.env.REMOTE_TONE_TEST === "1";
    return NextResponse.json({
      livekitUrl,
      relayTest,
      toneTest,
      ...tokens,
      ...(joined ? { lineKey, callId: joined.callId } : {}),
    });
  } catch (e) {
    return NextResponse.json({ error: e instanceof Error ? e.message : "token minting failed" }, { status: 500 });
  }
}
