"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import RecommendationRows from "@/components/RecommendationRows";
import { useAuth } from "@/contexts/AuthContext";
import { useLocation } from "@/contexts/LocationContext";
import { recommendationsApi, type RecommendationsResponse, type RecommendedEvent } from "@/lib/api";
import { MAX_PICKS, MAX_TRENDING, type GalaxyNode } from "@/lib/galaxyLayout";

// three.js needs the browser, so the 3D view is never rendered on the server
const TasteGalaxy = dynamic(() => import("@/components/TasteGalaxy"), {
  ssr: false,
  loading: () => <GalaxyLoading />,
});

function GalaxyLoading() {
  return (
    <div className="flex h-full w-full items-center justify-center bg-slate-950" aria-busy="true">
      <div className="h-16 w-16 animate-pulse rounded-full bg-orange-500/40 shadow-[0_0_60px_20px_rgba(249,115,22,0.35)]" />
    </div>
  );
}

function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

const nodeId = (e: RecommendedEvent, kind: "pick" | "trending") => e.event_id + kind;

function when(iso: string | null) {
  if (!iso) return null;
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? null
    : d.toLocaleString("en-IN", { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

/** /for-you — personal picks as a 3D "Taste Galaxy", with a plain list fallback. */
export default function ForYouPage() {
  const { user, profile, loading: authLoading } = useAuth();
  const { location, ready } = useLocation();
  const [data, setData] = useState<RecommendationsResponse | null>(null);
  const [failed, setFailed] = useState(false);
  const [view, setView] = useState<"3d" | "list" | null>(null);
  const [mode, setMode] = useState<"galaxy" | "ring">("galaxy");
  const [calm, setCalm] = useState(false);
  const [selected, setSelected] = useState<GalaxyNode | null>(null);

  const lat = location?.lat;
  const lng = location?.lng;
  const uid = user?.uid;

  // pick the view once in the browser: no WebGL or "reduce motion" → list
  useEffect(() => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    setCalm(reduce);
    setView(hasWebGL() && !reduce ? "3d" : "list");
    const phone = window.matchMedia?.("(max-width: 767px)");
    const apply = () => setMode(phone?.matches ? "ring" : "galaxy");
    apply();
    phone?.addEventListener?.("change", apply);
    return () => phone?.removeEventListener?.("change", apply);
  }, []);

  useEffect(() => {
    if (authLoading || !ready) return;
    let active = true;
    setFailed(false);
    recommendationsApi
      .get(lat != null && lng != null ? { lat, lng } : null)
      .then((res) => active && setData(res))
      .catch(() => active && setFailed(true))
      .finally(() => active && setSelected(null));
    return () => {
      active = false;
    };
  }, [authLoading, ready, uid, lat, lng]);

  const picks = useMemo(() => (data?.personalized ? data.recommended.slice(0, MAX_PICKS) : []), [data]);
  const trending = useMemo(() => {
    const ids = new Set(picks.map((e) => e.event_id));
    return (data?.trending ?? []).filter((e) => !ids.has(e.event_id)).slice(0, MAX_TRENDING);
  }, [data, picks]);
  const empty = data != null && picks.length === 0 && trending.length === 0;
  const name = profile?.name?.split(" ")[0];
  const selectedId = selected ? nodeId(selected.event, selected.kind) : null;

  const headline = !data
    ? "Mapping your taste…"
    : picks.length > 0
      ? `${picks.length} pick${picks.length === 1 ? "" : "s"} for you${name ? `, ${name}` : ""}`
      : "Trending around you";

  return (
    <div className="flex min-h-[calc(100vh-64px)] flex-col bg-slate-950">
      <header className="mx-auto flex w-full max-w-7xl flex-wrap items-end justify-between gap-4 px-6 pb-4 pt-8">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-orange-400">Your Taste Galaxy</p>
          <h1 className="text-3xl font-bold text-white sm:text-4xl" data-testid="for-you-headline">
            {headline}
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            {picks.length > 0
              ? "The closer an event is to the core, the better it matches what you book, save and like."
              : "Book, save or rate a few events and your own picks will appear here."}
          </p>
        </div>
        <div className="flex rounded-full border border-slate-700 p-1 text-sm" role="group" aria-label="View">
          {(["3d", "list"] as const).map((v) => (
            <button
              key={v}
              type="button"
              onClick={() => setView(v)}
              aria-pressed={view === v}
              data-testid={`view-${v}`}
              className={`rounded-full px-4 py-1.5 font-medium transition ${
                view === v ? "bg-orange-500 text-slate-950" : "text-slate-300 hover:text-white"
              }`}
            >
              {v === "3d" ? "3D galaxy" : "List view"}
            </button>
          ))}
        </div>
      </header>

      {failed && (
        <p className="mx-auto w-full max-w-7xl px-6 text-sm text-red-300" role="alert">
          We could not load your picks right now. Try again in a moment.
        </p>
      )}

      {view === "list" && <RecommendationRows />}

      {view === "3d" && data && !empty && (
        <div className="mx-auto grid w-full max-w-7xl flex-1 gap-4 px-6 pb-8 lg:grid-cols-[1fr_300px]">
          <div className="relative h-[62vh] min-h-[420px] overflow-hidden rounded-3xl border border-slate-800 lg:h-[70vh]">
            <TasteGalaxy
              recommended={picks}
              trending={trending}
              mode={mode}
              calm={calm}
              selectedId={selectedId}
              onSelect={setSelected}
            />
            <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap gap-3 rounded-xl bg-slate-950/70 px-3 py-2 text-xs text-slate-300 backdrop-blur">
              {mode === "galaxy" && (
                <span className="flex items-center gap-1.5">
                  <span className="h-2.5 w-2.5 rounded-full bg-orange-300 shadow-[0_0_8px_2px_rgba(249,115,22,0.6)]" /> You
                </span>
              )}
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm border-2 border-orange-500" /> Picked for you
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-sm border-2 border-sky-400" /> Trending
              </span>
              <span className="text-slate-500">
                {mode === "galaxy" ? "Drag to rotate · scroll to zoom · click a card" : "Swipe to spin · tap a card"}
              </span>
            </div>
          </div>

          <aside className="flex flex-col gap-3" aria-label="Your recommendations">
            {selected ? (
              <div className="rounded-2xl border border-orange-500/60 bg-slate-900 p-4" data-testid="galaxy-detail">
                <p className="text-xs font-semibold uppercase tracking-wide text-orange-400">
                  {selected.kind === "pick" ? `Pick #${selected.rank + 1}` : "Trending"}
                </p>
                <h2 className="mt-1 text-lg font-bold text-white">{selected.event.title}</h2>
                <p className="text-xs capitalize text-slate-400">
                  {[selected.event.event_type, selected.event.genre].filter(Boolean).join(" · ")}
                </p>
                {(selected.event.reason || selected.event.match?.[0]) && (
                  <p className="mt-2 text-sm text-blue-200">✨ {selected.event.reason || selected.event.match?.[0]}</p>
                )}
                <div className="mt-2 text-sm text-slate-300">
                  {when(selected.event.next_show_time) && <p>{when(selected.event.next_show_time)}</p>}
                  {selected.event.city && <p>{selected.event.city}</p>}
                  {selected.event.price_from != null && (
                    <p className="font-semibold text-emerald-300">From ₹{Math.round(selected.event.price_from)}</p>
                  )}
                </div>
                <div className="mt-4 flex gap-2">
                  <Link
                    href={selected.event.link}
                    data-testid="galaxy-book"
                    className="flex-1 rounded-xl bg-orange-500 px-4 py-2 text-center text-sm font-semibold text-slate-950 hover:bg-orange-400"
                  >
                    Book now
                  </Link>
                  <button
                    type="button"
                    onClick={() => setSelected(null)}
                    className="rounded-xl border border-slate-700 px-3 py-2 text-sm text-slate-300 hover:text-white"
                  >
                    Back
                  </button>
                </div>
              </div>
            ) : (
              <p className="rounded-2xl border border-slate-800 bg-slate-900/60 p-4 text-sm text-slate-400">
                Pick a card in the galaxy or from the list below to see why we chose it.
              </p>
            )}
            <ol className="flex max-h-[48vh] flex-col gap-1 overflow-y-auto" data-testid="galaxy-list">
              {[...picks.map((e, i) => ({ e, kind: "pick" as const, rank: i })),
                ...trending.map((e, i) => ({ e, kind: "trending" as const, rank: i }))].map(({ e, kind, rank }) => {
                const id = nodeId(e, kind);
                return (
                  <li key={id}>
                    <button
                      type="button"
                      onClick={() =>
                        setSelected({ event: e, kind, rank, lane: "", radius: 0, angle: 0, tilt: 0, position: [0, 0, 0] })
                      }
                      aria-current={selectedId === id}
                      className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-left text-sm transition ${
                        selectedId === id ? "bg-slate-800 text-white" : "text-slate-300 hover:bg-slate-900"
                      }`}
                    >
                      <span
                        className={`w-14 shrink-0 text-xs font-bold ${kind === "pick" ? "text-orange-400" : "text-sky-400"}`}
                      >
                        {kind === "pick" ? `#${rank + 1}` : "Trend"}
                      </span>
                      <span className="line-clamp-1">{e.title}</span>
                    </button>
                  </li>
                );
              })}
            </ol>
          </aside>
        </div>
      )}

      {view === "3d" && !data && !failed && (
        <div className="mx-auto h-[62vh] w-full max-w-7xl px-6 pb-8">
          <div className="h-full overflow-hidden rounded-3xl border border-slate-800">
            <GalaxyLoading />
          </div>
        </div>
      )}

      {view === "3d" && empty && (
        <div className="mx-auto w-full max-w-7xl px-6 py-10 text-center text-slate-300" data-testid="galaxy-empty">
          <p className="text-lg">Your galaxy is still empty.</p>
          <p className="mt-1 text-sm text-slate-400">
            <Link href="/browse" className="text-orange-400 underline">Browse shows</Link>
            {user ? (
              <>
                {" "}or{" "}
                <Link href="/profile#preferences" className="text-orange-400 underline">set your preferences</Link>
              </>
            ) : null}
            .
          </p>
        </div>
      )}
    </div>
  );
}
