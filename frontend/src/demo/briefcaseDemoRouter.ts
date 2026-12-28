import { parseDemoRequest } from "./demoStore";
import { handleCoreDemoRequest } from "./handlers/core";
import { handleMetisDemoRequest } from "./handlers/metis";
import { handleSitroomDemoRequest } from "./handlers/sitroom";
import { ensurePublicBriefcaseSnapshotLoaded } from "./publicSnapshot";

type HandlerFn = (req: ReturnType<typeof parseDemoRequest>) => unknown | undefined;

const HANDLERS: HandlerFn[] = [
  handleCoreDemoRequest,
  handleMetisDemoRequest,
  handleSitroomDemoRequest,
];

export async function handleDemoRequest<T>(
  url: string,
  options?: RequestInit & { timeoutMs?: number; cacheTtlMs?: number; noCache?: boolean }
): Promise<T> {
  await ensurePublicBriefcaseSnapshotLoaded();
  const req = parseDemoRequest(url, options);
  for (const handler of HANDLERS) {
    const result = handler(req);
    if (result !== undefined) {
      return result as T;
    }
  }
  console.warn(`[briefcase-demo] Unhandled demo endpoint (${req.method} ${req.path}); returning empty fallback.`);
  return {} as T;
}
