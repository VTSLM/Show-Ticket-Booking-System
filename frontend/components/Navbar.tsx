"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/contexts/AuthContext";
import { usePathname, useRouter } from "next/navigation";
import NotificationBell from "@/components/NotificationBell";
import { useLocation } from "@/contexts/LocationContext";

type MenuSection = { title: string; links: { href: string; label: string }[] };

export default function Navbar() {
  const { profile, loading, logout, isManager, isAdmin, isCritic } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const { location, openPicker } = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  const closeMenu = () => setMenuOpen(false);

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  // While the menu is open: Escape closes it, Tab stays inside, the page doesn't scroll.
  useEffect(() => {
    if (!menuOpen) return;
    const panel = panelRef.current;
    const menuButton = menuButtonRef.current;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel?.focus();

    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setMenuOpen(false);
        return;
      }
      if (e.key !== "Tab" || !panel) return;
      const items = panel.querySelectorAll<HTMLElement>("a[href], button");
      if (items.length === 0) return;
      const first = items[0];
      const last = items[items.length - 1];
      const atStart = document.activeElement === first || document.activeElement === panel;
      if (e.shiftKey && atStart) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("keydown", handleKey);
      document.body.style.overflow = previousOverflow;
      menuButton?.focus();
    };
  }, [menuOpen]);

  const handleLogout = async () => {
    closeMenu();
    await logout();
    router.push("/");
  };

  const user = loading ? null : profile;
  const isLoginPage = pathname === "/auth/login";

  const sections: MenuSection[] = [
    {
      title: "Explore",
      links: [
        { href: "/browse", label: "Browse Shows" },
        { href: "/for-you", label: "✨ For You" },
        { href: "/critics/lists", label: "Critic Lists" },
        { href: "/help", label: "Help" },
      ],
    },
  ];
  if (user) {
    sections.push({
      title: "My account",
      links: [
        { href: "/bookings", label: "My Bookings" },
        { href: "/tickets", label: "Tickets" },
        { href: "/wishlist", label: "❤️ Wishlist" },
        { href: "/support", label: "Support" },
        { href: "/profile", label: "Profile" },
      ],
    });
    if (isCritic) {
      sections.push({
        title: "Critic",
        links: [{ href: "/critics/dashboard", label: "Critic Dashboard" }],
      });
    }
    if (isManager) {
      sections.push({
        title: "Manager",
        links: [
          { href: "/manager", label: "Manager" },
          { href: "/manager/analytics", label: "Analytics" },
          ...(isAdmin
            ? []
            : [
                { href: "/verification/organizer", label: "Organizer Verification" },
                { href: "/venue-verification", label: "Venue Verification" },
              ]),
        ],
      });
    }
    if (isAdmin) {
      sections.push({
        title: "Admin",
        links: [
          { href: "/admin", label: "Admin" },
          { href: "/admin/venue-reviews", label: "Venue Reviews" },
          { href: "/admin/organizer-reviews", label: "Organizer Reviews" },
          { href: "/admin/organizers", label: "Organizers" },
          { href: "/admin/users", label: "Users" },
          { href: "/admin/cancellations", label: "Cancellations & Refunds" },
          { href: "/admin/payments", label: "Payments" },
        ],
      });
    }
  }

  return (
    <nav className="flex items-center justify-between gap-3 bg-[#1a1a2e] px-4 py-3 text-white shadow-lg sm:px-6">
      <Link href="/" className="whitespace-nowrap text-xl font-bold text-[#287cff]">
        🎫 TicketFlow
      </Link>

      <div className="flex min-w-0 items-center gap-2 text-sm sm:gap-4">
        <button
          type="button"
          onClick={openPicker}
          title="Set your location to see shows within 100 km"
          className="flex min-w-0 max-w-[11rem] items-center gap-1.5 rounded-full border border-slate-600 px-3 py-1 text-xs font-medium transition-colors hover:border-[#287cff] hover:text-white"
        >
          <span aria-hidden="true">📍</span>
          <span className="truncate">{location ? location.label : "Set location"}</span>
          <span aria-hidden="true" className="text-[10px] text-slate-400">▾</span>
        </button>

        {user ? (
          <>
            <NotificationBell />
            <Link
              href="/profile"
              className="hidden max-w-[12rem] truncate text-gray-300 underline-offset-4 hover:text-white hover:underline sm:inline"
              title="View and edit your profile"
            >
              {user.name}
            </Link>
          </>
        ) : !loading ? (
          <Link
            href={isLoginPage ? "/auth/register" : "/auth/login"}
            className="btn-primary hidden min-h-0 px-4 py-1.5 text-xs sm:inline-flex"
          >
            {isLoginPage ? "Register" : "Login"}
          </Link>
        ) : null}

        <button
          ref={menuButtonRef}
          type="button"
          onClick={() => setMenuOpen(true)}
          aria-label="Menu"
          aria-haspopup="dialog"
          aria-expanded={menuOpen}
          className="flex h-11 w-11 shrink-0 flex-col items-center justify-center gap-[5px] rounded-lg transition-colors hover:bg-white/10"
        >
          <span aria-hidden="true" className="h-0.5 w-6 rounded bg-white" />
          <span aria-hidden="true" className="h-0.5 w-6 rounded bg-white" />
          <span aria-hidden="true" className="h-0.5 w-6 rounded bg-white" />
        </button>
      </div>

      {menuOpen && (
        <div className="fixed inset-0 z-[900]">
          <style>{"@keyframes menu-slide-in { from { transform: translateX(100%); } }"}</style>
          <div aria-hidden="true" onClick={closeMenu} className="absolute inset-0 bg-black/70" />
          <div
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
            tabIndex={-1}
            className="absolute inset-y-0 right-0 flex w-80 max-w-[85vw] animate-[menu-slide-in_200ms_ease-out] flex-col border-l border-[#2a2f45] bg-[#121524] shadow-2xl outline-none motion-reduce:animate-none"
          >
            <div className="flex items-start justify-between gap-3 border-b border-[#2a2f45] bg-[#181c30] px-5 py-4">
              <div className="min-w-0">
                <p className="truncate text-lg font-bold">{user ? `Hey, ${user.name}!` : "Hey!"}</p>
                {user ? (
                  <Link href="/profile" onClick={closeMenu} className="text-xs text-[#4a91ff] hover:underline">
                    View and edit profile
                  </Link>
                ) : (
                  <p className="text-xs text-gray-400">Log in to see your bookings and tickets.</p>
                )}
              </div>
              <button
                type="button"
                onClick={closeMenu}
                aria-label="Close menu"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg text-xl text-gray-300 hover:bg-white/10 hover:text-white"
              >
                <span aria-hidden="true">✕</span>
              </button>
            </div>

            <div className="flex-1 overflow-y-auto overscroll-contain py-2">
              {sections.map((section) => (
                <div key={section.title} className="border-b border-[#2a2f45] py-2 last:border-b-0">
                  <p className="px-5 py-1 text-[11px] font-semibold uppercase tracking-wide text-gray-500">
                    {section.title}
                  </p>
                  {section.links.map((link) => (
                    <Link
                      key={link.href}
                      href={link.href}
                      onClick={closeMenu}
                      aria-current={pathname === link.href ? "page" : undefined}
                      className={`flex items-center justify-between px-5 py-2.5 text-sm hover:bg-[#1a1f36] hover:text-white ${
                        pathname === link.href ? "font-semibold text-[#4a91ff]" : "text-gray-200"
                      }`}
                    >
                      {link.label}
                      <span aria-hidden="true" className="text-gray-500">›</span>
                    </Link>
                  ))}
                </div>
              ))}
            </div>

            {!loading && (
              <div className="border-t border-[#2a2f45] px-5 py-4">
                {user ? (
                  <button type="button" onClick={handleLogout} className="btn-primary w-full text-sm">
                    Logout
                  </button>
                ) : (
                  <div className="flex gap-2">
                    <Link href="/auth/login" onClick={closeMenu} className="btn-secondary flex-1 text-sm">
                      Login
                    </Link>
                    <Link href="/auth/register" onClick={closeMenu} className="btn-primary flex-1 text-sm">
                      Register
                    </Link>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </nav>
  );
}
