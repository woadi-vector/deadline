import { operatorPresent } from "@/lib/livekit";
import { handle, reply } from "@/lib/returnApi";
import { status } from "@/lib/returnStore";

/** Return status poll, which is also the presence heartbeat. May start the single ring attempt. */
export async function POST(req: Request) {
  return handle(req, async (callerId) => reply(await status(callerId, operatorPresent)));
}
