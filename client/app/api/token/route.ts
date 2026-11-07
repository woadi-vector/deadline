import { NextResponse, type NextRequest } from "next/server";

import { callerTokens, operatorPresent } from "@/lib/livekit";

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
    if (!(await operatorPresent())) {
      return NextResponse.json({ error: "operator_unavailable" }, { status: 503 });
    }
    const tokens = await callerTokens(nickname.trim());
    const relayTest = process.env.LIVEKIT_LOCAL_TEST_RELAY === "1";
    const toneTest = process.env.REMOTE_TONE_TEST === "1";
    return NextResponse.json({ livekitUrl, relayTest, toneTest, ...tokens });
  } catch (e) {
    return NextResponse.json({ error: e instanceof Error ? e.message : "token minting failed" }, { status: 500 });
  }
}
