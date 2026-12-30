"use client";

import { useEffect, useRef, useState } from "react";
import { Notice } from "@/components/ui";

interface GoogleIdentity {
  initialize(options: { client_id: string; callback: (answer: { credential: string }) => void }): void;
  renderButton(parent: HTMLElement, options: Record<string, string | number>): void;
}

declare global {
  interface Window {
    google?: { accounts: { id: GoogleIdentity } };
  }
}

const SCRIPT = "https://accounts.google.com/gsi/client";
let loading: Promise<void> | null = null;

function loadScript(): Promise<void> {
  loading ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      loading = null;
      script.remove();
      reject(new Error("Google script did not load"));
    };
    document.head.append(script);
  });
  return loading;
}

/** Google draws the button itself; it returns a signed ID token that our API checks. */
export function GoogleButton({
  clientId,
  onCredential,
}: {
  clientId: string;
  onCredential: (credential: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const handler = useRef(onCredential);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    handler.current = onCredential;
  }, [onCredential]);

  useEffect(() => {
    let active = true;
    loadScript()
      .then(() => {
        const google = window.google?.accounts.id;
        if (!active || !box.current || !google) return;
        google.initialize({
          client_id: clientId,
          callback: (answer) => handler.current(answer.credential),
        });
        google.renderButton(box.current, { theme: "outline", size: "large", text: "continue_with", width: Math.min(320, box.current.clientWidth) });
      })
      .catch(() => active && setFailed(true));
    return () => {
      active = false;
    };
  }, [clientId]);

  if (failed) return <Notice tone="error">Google sign-in could not load. Use another way to sign in.</Notice>;
  return <div ref={box} className="min-h-11" />;
}
