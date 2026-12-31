"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/lib/roles";

const NAV = [
  { href: "#how-it-works", label: "How it works" },
  { href: "/features", label: "Features" },
  { href: "#what-to-report", label: "What to report" },
  { href: "#questions", label: "Questions" },
  { href: "/track", label: "Track a complaint" },
];

export function SiteHeader() {
  const { session, ready } = useAuth();
  const sentinel = useRef<HTMLDivElement>(null);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    if (!sentinel.current) return;
    const observer = new IntersectionObserver(([entry]) => setScrolled(!entry.isIntersecting));
    observer.observe(sentinel.current);
    return () => observer.disconnect();
  }, []);

  const signedIn = ready && session;
  const portalHref = signedIn ? homeFor(session.role) : "/login";

  return (
    <>
      <div ref={sentinel} aria-hidden className="absolute top-0 h-20 w-px" />
      <header data-scrolled={scrolled} className="site-header sticky top-0 z-10">
        <div className="mx-auto flex h-[72px] max-w-[1600px] items-center justify-between gap-6 px-4 md:px-12">
          <Link href="/" className="text-[20px] font-semibold tracking-[-0.03em] text-ink">
            TakrarSetu
          </Link>
          <nav aria-label="Main" className="flex items-center gap-7 text-base">
            {NAV.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className="hidden text-iron transition-colors duration-150 hover:text-ink lg:block"
              >
                {item.label}
              </Link>
            ))}
            <Link href={portalHref} className="btn-nav inline-flex h-[34px] items-center px-4">
              {signedIn ? "Open portal" : "Sign in"}
            </Link>
          </nav>
        </div>
      </header>
    </>
  );
}
