import React from "react";
import Link from "next/link";

/** The same white canvas as AppShell, for pages that open without a sign-in. */
export function PublicFrame({
  title,
  subtitle,
  back,
  nav,
  children,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  back?: { href: string; label: string };
  nav?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-[100dvh] flex-col md:p-5">
      <div className="canvas mx-auto flex w-full max-w-[1600px] flex-1 flex-col">
        <header className="border-b border-brand-100">
          <div className="page-width flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2.5">
            <Link href="/" className="py-1 text-[19px] leading-8 font-semibold tracking-[-0.03em]">
              TakrarSetu
            </Link>
            {nav}
          </div>
        </header>
        <main className="page-width flex-1 pt-8 pb-14 md:pt-10">
          {back && (
            <Link href={back.href} className="text-link mb-3 inline-block py-1 text-[14px] font-medium">
              {back.label}
            </Link>
          )}
          <h1 className="max-w-[860px] text-[32px] leading-[1.08] font-semibold tracking-[-0.035em] text-balance break-words md:text-[44px]">
            {title}
          </h1>
          {subtitle && (
            <p className="mt-3 max-w-[66ch] text-[15px] leading-6 text-iron md:text-[16px]">{subtitle}</p>
          )}
          <div className="mt-8 space-y-6">{children}</div>
        </main>
      </div>
    </div>
  );
}
