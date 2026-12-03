"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import toast from "react-hot-toast";
import { useAuth } from "@/contexts/AuthContext";
import {
  CriticList,
  TopRatedByCriticsItem,
  reviewsApi,
} from "@/lib/reviewsApi";

const fmtDate = (d?: string | null) =>
  d ? new Date(d).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "";

export default function CriticListsPage() {
  const { user, isCritic, loading: authLoading } = useAuth();
  const router = useRouter();

  const [topRated, setTopRated] = useState<TopRatedByCriticsItem[]>([]);
  const [publicLists, setPublicLists] = useState<CriticList[]>([]);
  const [myLists, setMyLists] = useState<CriticList[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // New list creation state (for approved critics)
  const [showCreate, setShowCreate] = useState(false);
  const [newTitle, setNewTitle] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [creating, setCreating] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [top, pub] = await Promise.all([
        reviewsApi.topRatedByCritics(20),
        reviewsApi.criticLists(),
      ]);
      setTopRated(top);
      setPublicLists(pub);

      if (user && isCritic) {
        const token = await user.getIdToken();
        const mine = await reviewsApi.criticLists({ mine: true, token });
        setMyLists(mine);
      } else {
        setMyLists([]);
      }
    } catch (err: any) {
      setError(err.message || "Failed to load critic ranked lists");
    } finally {
      setLoading(false);
    }
  }, [user, isCritic]);

  useEffect(() => {
    if (authLoading) return;
    loadData();
  }, [authLoading, loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!user) return;
    if (newTitle.trim().length < 3) {
      toast.error("List title must be at least 3 characters.");
      return;
    }
    setCreating(true);
    try {
      const token = await user.getIdToken();
      const created = await reviewsApi.createCriticList(token, {
        title: newTitle.trim(),
        description: newDesc.trim() || undefined,
      });
      toast.success("Ranked list created! Add shows to it now.");
      setNewTitle("");
      setNewDesc("");
      setShowCreate(false);
      router.push(`/critics/lists/${created.id}`);
    } catch (err: any) {
      toast.error(err.message || "Could not create list");
    } finally {
      setCreating(false);
    }
  };

  return (
    <main className="container-page space-y-10 py-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold text-white">
            Critic Ranked Lists &amp; Leaderboard
          </h1>
          <p className="mt-1 text-sm text-slate-400">
            Top-rated shows by verified critics and curated ranked lists.
          </p>
        </div>
        {isCritic && (
          <div className="flex flex-wrap gap-2">
            <Link href="/critics/dashboard" className="btn-secondary text-sm">
              Critic Dashboard
            </Link>
            <button
              type="button"
              onClick={() => setShowCreate((v) => !v)}
              className="btn-primary text-sm"
            >
              {showCreate ? "Close Form" : "+ Create New List"}
            </button>
          </div>
        )}
      </div>

      {isCritic && showCreate && (
        <form onSubmit={handleCreate} className="card p-5 space-y-4 border-blue-500/40">
          <h2 className="text-lg font-bold text-white">Create Curated Ranked List</h2>
          <div>
            <label htmlFor="list-title" className="mb-1 block text-xs font-medium text-slate-300">
              List Title
            </label>
            <input
              id="list-title"
              type="text"
              className="input"
              placeholder='e.g. "Top 10 Thrillers of 2026"'
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              maxLength={255}
              required
            />
          </div>
          <div>
            <label htmlFor="list-desc" className="mb-1 block text-xs font-medium text-slate-300">
              Description <span className="text-slate-500">(optional)</span>
            </label>
            <textarea
              id="list-desc"
              className="input min-h-[80px]"
              placeholder="Explain the theme or criteria for this ranking..."
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              maxLength={2000}
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowCreate(false)}
              className="btn-secondary text-sm"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating}
              className="btn-primary text-sm disabled:opacity-60"
            >
              {creating ? "Creating..." : "Create & Add Shows"}
            </button>
          </div>
        </form>
      )}

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-950/30 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      {loading ? (
        <p className="py-12 text-center text-slate-400">Loading critic rankings…</p>
      ) : (
        <>
          {/* Section 1: My Curated Lists (Critics only) */}
          {isCritic && (
            <section className="space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="text-xl font-bold text-white">My Curated Lists</h2>
                <span className="text-xs text-slate-400">{myLists.length} list(s)</span>
              </div>
              {myLists.length === 0 ? (
                <div className="card px-5 py-8 text-center text-sm text-slate-400">
                  You haven&apos;t created any ranked lists yet. Click{" "}
                  <button
                    type="button"
                    onClick={() => setShowCreate(true)}
                    className="text-blue-400 hover:underline"
                  >
                    + Create New List
                  </button>{" "}
                  to curate your first list.
                </div>
              ) : (
                <div className="grid gap-4 md:grid-cols-2">
                  {myLists.map((list) => (
                    <Link
                      key={list.id}
                      href={`/critics/lists/${list.id}`}
                      className="card p-5 block space-y-2 transition-colors hover:border-blue-500/50"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <h3 className="font-bold text-white">{list.title}</h3>
                        <span
                          className={`rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${
                            list.is_published
                              ? "border-emerald-500/30 bg-emerald-500/20 text-emerald-300"
                              : "border-slate-600 bg-slate-700/40 text-slate-300"
                          }`}
                        >
                          {list.is_published ? "Published" : "Draft"}
                        </span>
                      </div>
                      {list.description && (
                        <p className="line-clamp-2 text-xs text-slate-400">{list.description}</p>
                      )}
                      <p className="text-xs text-slate-500">
                        {list.items.length} ranked show{list.items.length === 1 ? "" : "s"} · Updated{" "}
                        {fmtDate(list.updated_at)}
                      </p>
                    </Link>
                  ))}
                </div>
              )}
            </section>
          )}

          {/* Section 2: Top-Rated by Critics Leaderboard */}
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-xl font-bold text-white">Top-Rated by Critics</h2>
                <p className="text-xs text-slate-400">
                  Shows ranked by live average verified critic score (out of 10).
                </p>
              </div>
            </div>

            {topRated.length === 0 ? (
              <div className="card px-5 py-10 text-center text-sm text-slate-400">
                No critic reviews published yet.
              </div>
            ) : (
              <div className="grid gap-3">
                {topRated.map((item, idx) => (
                  <Link
                    key={item.event_id}
                    href={`/events/${item.event_id}/reviews`}
                    className="card flex items-center gap-4 p-4 transition-colors hover:border-blue-500/50"
                  >
                    <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-500/15 text-base font-extrabold text-blue-400">
                      #{idx + 1}
                    </div>
                    {item.event_poster ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img
                        src={item.event_poster}
                        alt={item.event_title}
                        className="h-16 w-12 shrink-0 rounded object-cover border border-slate-700"
                      />
                    ) : (
                      <div className="flex h-16 w-12 shrink-0 items-center justify-center rounded border border-slate-700 bg-slate-800 text-xs text-slate-500">
                        🎬
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <h3 className="truncate text-base font-bold text-white">
                        {item.event_title}
                      </h3>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {item.total_critic_reviews} critic review
                        {item.total_critic_reviews === 1 ? "" : "s"} ·{" "}
                        <span
                          className={
                            item.critic_fresh_percentage >= 60
                              ? "text-emerald-400"
                              : "text-amber-400"
                          }
                        >
                          {item.critic_fresh_percentage}% Fresh
                        </span>
                      </p>
                    </div>
                    <div className="shrink-0 text-right">
                      <p className="text-xl font-extrabold text-blue-400">
                        {item.average_critic_score.toFixed(1)}
                        <span className="text-xs font-normal text-slate-500">/10</span>
                      </p>
                      <span className="text-xs text-slate-400">Read reviews →</span>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </section>

          {/* Section 3: Curated Critic Lists */}
          <section className="space-y-4">
            <div>
              <h2 className="text-xl font-bold text-white">Curated Critic Lists</h2>
              <p className="text-xs text-slate-400">
                Editorial rankings published by TicketFlow verified critics.
              </p>
            </div>

            {publicLists.length === 0 ? (
              <div className="card px-5 py-10 text-center text-sm text-slate-400">
                No curated critic lists published yet.
              </div>
            ) : (
              <div className="grid gap-4 md:grid-cols-2">
                {publicLists.map((list) => (
                  <Link
                    key={list.id}
                    href={`/critics/lists/${list.id}`}
                    className="card p-5 flex flex-col justify-between space-y-3 transition-colors hover:border-blue-500/50"
                  >
                    <div className="space-y-1.5">
                      <h3 className="text-lg font-bold text-white">{list.title}</h3>
                      <p className="text-xs text-slate-400">
                        By{" "}
                        <span className="font-medium text-slate-200">
                          {list.author_name || "Critic"}
                        </span>
                        {list.author_publication && (
                          <span className="text-slate-500"> · {list.author_publication}</span>
                        )}
                      </p>
                      {list.description && (
                        <p className="line-clamp-2 text-sm text-slate-300">{list.description}</p>
                      )}
                    </div>

                    {list.items.length > 0 && (
                      <ol className="space-y-1 border-t border-slate-800 pt-2 text-xs text-slate-300">
                        {list.items.slice(0, 3).map((item) => (
                          <li key={item.id} className="truncate">
                            <span className="mr-1.5 font-bold text-blue-400">#{item.rank}</span>
                            {item.event_title || "Untitled Show"}
                          </li>
                        ))}
                        {list.items.length > 3 && (
                          <li className="text-slate-500">
                            + {list.items.length - 3} more…
                          </li>
                        )}
                      </ol>
                    )}

                    <div className="flex items-center justify-between text-xs text-slate-500">
                      <span>
                        {list.items.length} item{list.items.length === 1 ? "" : "s"}
                      </span>
                      <span className="font-medium text-blue-400">View full list →</span>
                    </div>
                  </Link>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
