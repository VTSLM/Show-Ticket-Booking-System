"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Site footer with the links users look for on a booking site (D1).
// Hidden on dashboards, sign-in and checkout, where it only adds clutter.
const HIDDEN_ON = ["/manager", "/admin", "/auth", "/payment"];

const COLUMNS: { title: string; links: { href: string; label: string }[] }[] = [
  {
    title: "Discover",
    links: [
      { href: "/browse", label: "Browse shows" },
      { href: "/", label: "Recommended for you" },
    ],
  },
  {
    title: "Your account",
    links: [
      { href: "/bookings", label: "My bookings" },
      { href: "/tickets", label: "My tickets" },
      { href: "/wishlist", label: "Wishlist" },
      { href: "/profile", label: "Profile" },
    ],
  },
  {
    title: "Help",
    links: [
      { href: "/help", label: "Help and FAQs" },
      { href: "/support", label: "Contact support" },
      { href: "/verification/organizer", label: "Sell tickets with us" },
    ],
  },
];

export default function Footer() {
  const pathname = usePathname() || "/";
  if (HIDDEN_ON.some((p) => pathname.startsWith(p)) || /^\/shows\/[^/]+\/seats/.test(pathname)) return null;

  return (
    <footer className="border-t border-slate-800 bg-[#0b0e16] text-sm text-slate-400">
      <div className="mx-auto grid max-w-7xl gap-8 px-6 py-10 sm:grid-cols-2 lg:grid-cols-4">
        <div>
          <Link href="/" className="text-lg font-bold text-[#287cff]">🎫 TicketFlow</Link>
          <p className="mt-2 max-w-xs text-xs leading-relaxed text-slate-500">
            Movies, concerts and theatre in one place. Pick your seats, pay and get your e-ticket.
          </p>
        </div>
        {COLUMNS.map((col) => (
          <nav key={col.title} aria-label={col.title}>
            <h2 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-300">{col.title}</h2>
            <ul className="space-y-2">
              {col.links.map((l) => (
                <li key={l.href}>
                  <Link href={l.href} className="hover:text-white">{l.label}</Link>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="border-t border-slate-800/80 px-6 py-4 text-center text-xs text-slate-500">
        © {new Date().getFullYear()} TicketFlow · IT314 course project, DA-IICT · Test payments only
      </div>
    </footer>
  );
}
