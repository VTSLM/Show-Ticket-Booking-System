"use client";

import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";

// Next.js keeps the scroll position when the new page's first render (often a
// short loading state) is already in view, so opening an event from the bottom
// of Browse landed at the bottom of the event page (#267). Start every new page
// at the top, but leave back/forward navigation to the browser's restoration.
export default function ScrollToTop() {
  const pathname = usePathname();
  const fromHistory = useRef(false);
  const first = useRef(true);

  useEffect(() => {
    const onPop = () => {
      fromHistory.current = true;
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    if (fromHistory.current) {
      fromHistory.current = false;
      return;
    }
    if (window.location.hash) return;
    window.scrollTo({ top: 0, left: 0, behavior: "instant" as ScrollBehavior });
  }, [pathname]);

  return null;
}
