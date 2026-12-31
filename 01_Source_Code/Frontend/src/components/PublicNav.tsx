import Link from "next/link";

const LINKS = [
  { href: "/features", label: "Features" },
  { href: "/rules", label: "Live rules" },
  { href: "/app", label: "App" },
  { href: "/policies", label: "Privacy and rules" },
  { href: "/login", label: "Sign in" },
];

/** Links between the public pages. */
export function PublicNav() {
  return (
    <nav aria-label="Main" className="flex flex-wrap gap-x-5 text-[15px]">
      {LINKS.map((link) => (
        <Link key={link.href} href={link.href} className="py-2 text-iron transition-colors hover:text-ink">
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
