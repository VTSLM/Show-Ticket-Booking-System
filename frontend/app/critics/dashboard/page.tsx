"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "@/contexts/AuthContext";
import { CriticAnalytics, formatCriticRating, reviewsApi } from "@/lib/reviewsApi";
import { profileApi, TwoFAStatus } from "@/lib/profileApi";

const fmtDate = (d: string) =>
  new Date(d).toLocaleDateString("en-IN", { dateStyle: "medium" });

const STATUS_BADGE: Record<string, string> = {
  published: "bg-emerald-500/20 text-emerald-300 border-emerald-500/30",
  draft: "bg-slate-600/30 text-slate-300 border-slate-500/30",
  scheduled: "bg-amber-500/20 text-amber-300 border-amber-500/30",
};

export default function CriticDashboardPage() {
  const { user, profile, isCritic, loading: authLoading } = useAuth();
  const [data, setData] = useState<CriticAnalytics | null>(null);
  const [twofa, setTwofa] = useState<TwoFAStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | "published" | "draft" | "scheduled">("all");

  useEffect(() => {
    if (authLoading) return;
    if (!user || !isCritic) {
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    user
      .getIdToken()
      .then((token: string) =>
        Promise.all([
          reviewsApi.criticAnalytics(token),
          profileApi.twofaStatus().catch(() => null),
        ])
      )
      .then(([res, twofaRes]: [CriticAnalytics, TwoFAStatus | null]) => {
        if (active) {
          setData(res);
          setTwofa(twofaRes);
        }
      })
      .catch((err: any) => {
        if (active) setError(err.message || "Failed to load critic analytics");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [user, isCritic, authLoading]);

  if (authLoading || loading) {
    return (
      <main className="container-page py-12 text-center">
        <p className="text-slate-400">Loading critic dashboard…</p>
      </main>
    );
  }

  if (!user || !isCritic) {
    return (
      <main className="container-page py-12 text-center">
        <h1 className="text-2xl font-bold text-white">Critic Dashboard</h1>
        <p className="mt-2 text-slate-400">
          This dashboard is restricted to verified film critics.
        </p>
        <Link href="/browse" className="btn-primary mt-6 inline-block">
          Browse Shows
        </Link>
      </main>
    );
  }

  const filteredReviews = (data?.reviews || []).filter((r) =>
    statusFilter === "all" ? true : r.status === statusFilter
  );

  return (
    <main className="container-page space-y-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-3xl font-extrabold text-white">Critic Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400">
            Track views, helpful votes, shares, and comments across your reviews.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {profile?.id && (
            <Link href={`/critics/${profile.id}`} className="btn-secondary text-sm">
              Public Critic Profile
            </Link>
          )}
          <Link href="/critics/lists" className="btn-primary text-sm">
            Manage Ranked Lists
          </Link>
        </div>
      </div>

      {twofa && !twofa.is_2fa_enabled && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-500/40 bg-amber-950/25 p-4 text-sm text-amber-200">
          <div>
            <p className="font-semibold">Protect your critic account with Email OTP 2FA</p>
            <p className="text-xs text-amber-300/80">
              Enable two-factor authentication via email OTP so review and list publishing stays verified.
            </p>
          </div>
          <Link href="/profile#twofa" className="btn-secondary text-xs">
            Enable 2FA →
          </Link>
        </div>
      )}

      {twofa && twofa.is_2fa_enabled && !twofa.session_verified && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-blue-500/40 bg-blue-950/25 p-4 text-sm text-blue-200">
          <div>
            <p className="font-semibold">Email OTP verification required to publish</p>
            <p className="text-xs text-blue-300/80">
              2FA is active on your account. Verify your session with a 6-digit email code before publishing reviews or lists.
            </p>
          </div>
          <Link href="/profile#twofa" className="btn-primary text-xs">
            Verify OTP →
          </Link>
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-red-500/40 bg-red-950/30 p-4 text-sm text-red-300">
          {error}
        </div>
      )}

      {data && (
        <>
          <section className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="card p-5 text-center">
              <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">Total Views</p>
              <p className="mt-2 text-3xl font-bold text-blue-400">{data.total_views}</p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">Helpful Votes</p>
              <p className="mt-2 text-3xl font-bold text-emerald-400">{data.total_upvotes}</p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">Shares</p>
              <p className="mt-2 text-3xl font-bold text-purple-400">{data.total_shares}</p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">Comments</p>
              <p className="mt-2 text-3xl font-bold text-amber-400">{data.total_comments}</p>
            </div>
          </section>

          <section className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <div className="card p-5 text-center">
              <p className="text-xs uppercase tracking-widest text-slate-400">Total Reviews</p>
              <p className="mt-1 text-2xl font-bold text-white">{data.total_reviews}</p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs uppercase tracking-widest text-slate-400">Published</p>
              <p className="mt-1 text-2xl font-bold text-emerald-300">{data.published_count}</p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs uppercase tracking-widest text-slate-400">Drafts / Scheduled</p>
              <p className="mt-1 text-2xl font-bold text-amber-300">
                {data.draft_count} / {data.scheduled_count}
              </p>
            </div>
            <div className="card p-5 text-center">
              <p className="text-xs uppercase tracking-widest text-slate-400">Avg Score</p>
              <p className="mt-1 text-2xl font-bold text-blue-300">
                {data.average_rating.toFixed(1)}
                <span className="text-sm text-slate-500">/10</span>
              </p>
            </div>
          </section>

          <section className="card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="text-lg font-bold text-white">Review Performance</h2>
              <div className="flex flex-wrap gap-2">
                {(["all", "published", "draft", "scheduled"] as const).map((tab) => (
                  <button
                    key={tab}
                    type="button"
                    onClick={() => setStatusFilter(tab)}
                    className={`rounded-full border px-3 py-1 text-xs capitalize transition-colors ${
                      statusFilter === tab
                        ? "border-blue-500 bg-blue-500/20 text-blue-300"
                        : "border-slate-700 text-slate-400 hover:text-white"
                    }`}
                  >
                    {tab}
                  </button>
                ))}
              </div>
            </div>

            {filteredReviews.length === 0 ? (
              <div className="py-10 text-center text-sm text-slate-400">
                No reviews match this filter yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-400">
                      <th className="py-3 pr-4">Show / Headline</th>
                      <th className="py-3 pr-4">Status</th>
                      <th className="py-3 pr-4">Rating</th>
                      <th className="py-3 pr-4 text-right">Views</th>
                      <th className="py-3 pr-4 text-right">Helpful</th>
                      <th className="py-3 pr-4 text-right">Shares</th>
                      <th className="py-3 pr-4 text-right">Comments</th>
                      <th className="py-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {filteredReviews.map((rev) => {
                      const fmt = formatCriticRating(
                        rev.rating,
                        rev.rating_scale,
                        rev.display_rating
                      );
                      return (
                        <tr key={rev.id} className="hover:bg-slate-900/40">
                          <td className="py-3 pr-4">
                            <p className="font-semibold text-white">{rev.event_title}</p>
                            <p className="text-xs text-slate-400">{rev.headline}</p>
                            <p className="text-[11px] text-slate-500">
                              {rev.status === "scheduled" && rev.scheduled_for
                                ? `Scheduled for ${fmtDate(rev.scheduled_for)}`
                                : fmtDate(rev.published_at)}
                            </p>
                          </td>
                          <td className="py-3 pr-4">
                            <span
                              className={`inline-block rounded-full border px-2.5 py-0.5 text-xs capitalize ${
                                STATUS_BADGE[rev.status] || STATUS_BADGE.draft
                              }`}
                            >
                              {rev.status}
                            </span>
                          </td>
                          <td className="py-3 pr-4 font-semibold text-blue-400">
                            {fmt.primary}
                          </td>
                          <td className="py-3 pr-4 text-right text-slate-200">{rev.views_count}</td>
                          <td className="py-3 pr-4 text-right text-emerald-300">{rev.upvotes_count}</td>
                          <td className="py-3 pr-4 text-right text-purple-300">{rev.shares_count}</td>
                          <td className="py-3 pr-4 text-right text-amber-300">{rev.comments_count}</td>
                          <td className="py-3 text-right">
                            <Link
                              href={`/events/${rev.event_id}/reviews`}
                              className="text-xs font-medium text-blue-400 hover:underline"
                            >
                              Open →
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
