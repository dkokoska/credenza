import { parseDemoRequest } from "./demoStore";
import { handleBaseballDemoRequest } from "./handlers/baseball";
import { handleChefDemoRequest } from "./handlers/chef";
import { handleCoreDemoRequest } from "./handlers/core";
import { handleGamesDemoRequest } from "./handlers/games";
import { handleMetisDemoRequest } from "./handlers/metis";
import { handlePhotosDemoRequest } from "./handlers/photos";
import { handleReelDemoRequest } from "./handlers/reel";
import { handleSidequestDemoRequest } from "./handlers/sidequest";
import { handleSitroomDemoRequest } from "./handlers/sitroom";
import { handleStocksDemoRequest } from "./handlers/stocks";
import { handleTripsDemoRequest } from "./handlers/trips";
import { handleWatchroomDemoRequest } from "./handlers/watchroom";

type HandlerFn = (req: ReturnType<typeof parseDemoRequest>) => unknown | undefined;

const HANDLERS: HandlerFn[] = [
  handleCoreDemoRequest,
  handleMetisDemoRequest,
  handleStocksDemoRequest,
  handleSitroomDemoRequest,
  handleChefDemoRequest,
  handleSidequestDemoRequest,
  handleGamesDemoRequest,
  handleBaseballDemoRequest,
  handlePhotosDemoRequest,
  handleWatchroomDemoRequest,
  handleReelDemoRequest,
  handleTripsDemoRequest,
];

export async function handleDemoRequest<T>(
  url: string,
  options?: RequestInit & { timeoutMs?: number; cacheTtlMs?: number; noCache?: boolean }
): Promise<T> {
  const req = parseDemoRequest(url, options);
  for (const handler of HANDLERS) {
    const result = handler(req);
    if (result !== undefined) {
      return result as T;
    }
  }
  // Safe fallback for any unhandled secondary endpoints so demo screens never crash
  console.warn(`[credenza-demo] Unhandled demo endpoint (${req.method} ${req.path}); returning empty fallback.`);
  return {} as T;
}
