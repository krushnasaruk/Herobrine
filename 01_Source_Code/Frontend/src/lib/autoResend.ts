import { useEffect, useRef } from "react";
import { ApiError } from "./api.ts";

const FIRST_RETRY_MS = 3_000;
const RETRY_MS = 15_000;

/** True when the server never answered, so nobody knows if the request arrived. */
export function isConnectionError(error: unknown): boolean {
  if (error instanceof ApiError) return [502, 503, 504].includes(error.status);
  return error instanceof TypeError;
}

/**
 * While something the citizen already sent is waiting, send it again as soon as the device
 * reconnects. A slow repeat covers a server that was down while the device stayed online.
 */
export function useAutoResend(waiting: boolean, send: () => Promise<void>) {
  const latest = useRef(send);
  useEffect(() => { latest.current = send; });
  useEffect(() => {
    if (!waiting) return;
    let running = false;
    const attempt = async () => {
      if (running || !navigator.onLine) return;
      running = true;
      try {
        await latest.current();
      } finally {
        running = false;
      }
    };
    window.addEventListener("online", attempt);
    const first = window.setTimeout(attempt, FIRST_RETRY_MS);
    const timer = window.setInterval(attempt, RETRY_MS);
    return () => {
      window.removeEventListener("online", attempt);
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [waiting]);
}
