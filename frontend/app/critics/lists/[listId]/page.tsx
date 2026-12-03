"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import toast from "react-hot-toast";
import { useAuth } from "@/contexts/AuthContext";
import {
  CriticEventOption,
  CriticList,
  reviewsApi,
} from "@/lib/reviewsApi";

type EditableItem = {
  event_id: string;
  event_title: string;
  event_poster?: string | null;
  commentary: string;
};

const fmtDate = (d?: string | null) =>
  d ? new Date(d).toLocaleDateString("en-IN", { dateStyle: "medium" }) : "";

export default function CriticListDetailPage() {
  const params = useParams();
  const listId = params.listId as string;
  const router = useRouter();
  const { user, profile, isAdmin, loading: authLoading } = useAuth();

  const [list, setList] = useState<CriticList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Editing state (owner / admin only)
  const [editing, setEditing] = useState(false);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [editItems, setEditItems] = useState<EditableItem[]>([]);
  const [events, setEvents] = useState<CriticEventOption[]>([]);
  const [selectedEventId, setSelectedEventId] = useState("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);

  const canEdit = Boolean(
    list && profile && (profile.id === list.user_id || isAdmin)
  );

  const loadList = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const token = user ? await user.getIdToken() : null;
      const data = await reviewsApi.criticList(listId, token);
      setList(data);
      setTitle(data.title);
      setDescription(data.description || "");
      setEditItems(
        data.items.map((it) => ({
          event_id: it.event_id,
          event_title: it.event_title || "Untitled Show",
          event_poster: it.event_poster,
          commentary: it.commentary || "",
        }))
      );
    } catch (err: any) {
      setError(err.message || "Could not load critic list");
    } finally {
      setLoading(false);
    }
  }, [listId, user]);

  useEffect(() => {
    if (authLoading) return;
    loadList();
  }, [authLoading, loadList]);

  useEffect(() => {
    if (!editing) return;
    reviewsApi
      .listEventsForLists()
      .then((ev) => setEvents(ev))
      .catch(() => {});
  }, [editing]);

  const handleAddEvent = () => {
    if (!selectedEventId) return;
    if (editItems.some((it) => it.event_id === selectedEventId)) {
      toast.error("That show is already in this list.");
      return;
    }
    const found = events.find((e) => e.id === selectedEventId);
    if (!found) return;
    setEditItems((prev) => [
      ...prev,
      {
        event_id: found.id,
        event_title: found.title,
        event_poster: found.poster_url,
        commentary: "",
      },
    ]);
    setSelectedEventId("");
  };

  const moveItem = (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= editItems.length) return;
    setEditItems((prev) => {
      const copy = [...prev];
      const [moved] = copy.splice(idx, 1);
      copy.splice(target, 0, moved);
      return copy;
    });
  };

  const removeItem = (idx: number) => {
    setEditItems((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSaveAll = async () => {
    if (!user || !list) return;
    if (title.trim().length < 3) {
      toast.error("Title must be at least 3 characters.");
      return;
    }
    setSaving(true);
    try {
      const token = await user.getIdToken();
      await reviewsApi.updateCriticList(token, list.id, {
        title: title.trim(),
        description: description.trim(),
      });
      const updated = await reviewsApi.setCriticListItems(
        token,
        list.id,
        editItems.map((it, idx) => ({
          event_id: it.event_id,
          rank: idx + 1,
          commentary: it.commentary.trim() || undefined,
        }))
      );
      setList(updated);
      setEditing(false);
      toast.success("Ranked list saved");
    } catch (err: any) {
      toast.error(err.message || "Failed to save list");
    } finally {
      setSaving(false);
    }
  };

  const handleTogglePublish = async () => {
    if (!user || !list) return;
    setSaving(true);
    try {
      const token = await user.getIdToken();
      const updated = await reviewsApi.updateCriticList(token, list.id, {
        is_published: !list.is_published,
      });
      setList(updated);
      toast.success(updated.is_published ? "List published!" : "List moved to drafts");
    } catch (err: any) {
      toast.error(err.message || "Failed to update publish status");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!user || !list) return;
    if (!confirm("Delete this ranked list permanently?")) return;
    setDeleting(true);
    try {
      const token = await user.getIdToken();
      await reviewsApi.deleteCriticList(token, list.id);
      toast.success("List deleted");
      router.push("/critics/lists");
    } catch (err: any) {
      toast.error(err.message || "Failed to delete list");
      setDeleting(false);
    }
  };

  if (loading || authLoading) {
    return (
      <main className="container-page py-12 text-center text-slate-400">
        Loading ranked list…
      </main>
    );
  }

  if (error || !list) {
    return (
      <main className="container-page py-12 text-center">
        <p className="text-red-400">{error || "Ranked list not found."}</p>
        <Link href="/critics/lists" className="btn-secondary mt-4 inline-block text-sm">
          ← Back to Critic Lists
        </Link>
      </main>
    );
  }

  const availableEvents = events.filter(
    (ev) => !editItems.some((it) => it.event_id === ev.id)
  );

  return (
    <main className="container-page space-y-6 py-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link href="/critics/lists" className="text-sm text-blue-400 hover:underline">
          ← Back to Critic Lists
        </Link>

        {canEdit && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => setEditing((v) => !v)}
              className="btn-secondary text-sm"
            >
              {editing ? "Cancel Edit" : "Edit List & Rankings"}
            </button>
            <button
              type="button"
              onClick={handleTogglePublish}
              disabled={saving}
              className="btn-primary text-sm disabled:opacity-60"
            >
              {list.is_published ? "Unpublish" : "Publish List"}
            </button>
            <button
              type="button"
              onClick={handleDelete}
              disabled={deleting}
              className="rounded-lg border border-red-500/40 bg-red-950/30 px-3 py-1.5 text-sm font-medium text-red-300 hover:bg-red-900/40 disabled:opacity-60"
            >
              {deleting ? "Deleting..." : "Delete"}
            </button>
          </div>
        )}
      </div>

      {/* Header Card */}
      <section className="card p-5 space-y-3">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <h1 className="text-3xl font-extrabold text-white">{list.title}</h1>
          <span
            className={`rounded-full border px-3 py-0.5 text-xs font-medium ${
              list.is_published
                ? "border-emerald-500/30 bg-emerald-500/20 text-emerald-300"
                : "border-amber-500/30 bg-amber-500/20 text-amber-300"
            }`}
          >
            {list.is_published ? "Published" : "Draft"}
          </span>
        </div>

        <p className="text-sm text-slate-400">
          Curated by{" "}
          <Link
            href={`/critics/${list.user_id}`}
            className="font-semibold text-blue-400 hover:underline"
          >
            {list.author_name || "Verified Critic"}
          </Link>
          {list.author_publication && (
            <span className="text-slate-500"> · {list.author_publication}</span>
          )}
          {list.published_at && (
            <span className="text-slate-500"> · Published {fmtDate(list.published_at)}</span>
          )}
        </p>

        {list.description && (
          <p className="whitespace-pre-line text-sm text-slate-200">{list.description}</p>
        )}
      </section>

      {/* Owner Editor */}
      {canEdit && editing ? (
        <section className="card p-5 space-y-5 border-blue-500/40">
          <h2 className="text-lg font-bold text-white">Edit List Details &amp; Items</h2>

          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                List Title
              </label>
              <input
                type="text"
                className="input"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={255}
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-300">
                Description
              </label>
              <textarea
                className="input min-h-[80px]"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                maxLength={2000}
              />
            </div>
          </div>

          <div className="border-t border-slate-800 pt-4 space-y-3">
            <h3 className="text-sm font-semibold text-white">Add Show to Ranking</h3>
            <div className="flex flex-wrap gap-2">
              <select
                className="input flex-1 min-w-[220px]"
                value={selectedEventId}
                onChange={(e) => setSelectedEventId(e.target.value)}
              >
                <option value="">Select a published show…</option>
                {availableEvents.map((ev) => (
                  <option key={ev.id} value={ev.id}>
                    {ev.title} {ev.genre ? `(${ev.genre})` : ""}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleAddEvent}
                disabled={!selectedEventId}
                className="btn-secondary text-sm disabled:opacity-50"
              >
                + Add Show
              </button>
            </div>
          </div>

          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-white">
              Ranked Items ({editItems.length})
            </h3>
            {editItems.length === 0 ? (
              <p className="text-xs text-slate-400">No shows added yet.</p>
            ) : (
              editItems.map((it, idx) => (
                <div
                  key={it.event_id}
                  className="rounded-lg border border-slate-800 bg-slate-900/50 p-3 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="rounded bg-blue-500/20 px-2 py-0.5 text-xs font-bold text-blue-300">
                        #{idx + 1}
                      </span>
                      <span className="truncate font-semibold text-white">
                        {it.event_title}
                      </span>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      <button
                        type="button"
                        onClick={() => moveItem(idx, -1)}
                        disabled={idx === 0}
                        className="rounded border border-slate-700 px-2 py-0.5 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-40"
                        title="Move up"
                      >
                        ↑
                      </button>
                      <button
                        type="button"
                        onClick={() => moveItem(idx, 1)}
                        disabled={idx === editItems.length - 1}
                        className="rounded border border-slate-700 px-2 py-0.5 text-xs text-slate-300 hover:bg-slate-800 disabled:opacity-40"
                        title="Move down"
                      >
                        ↓
                      </button>
                      <button
                        type="button"
                        onClick={() => removeItem(idx)}
                        className="rounded border border-red-500/40 px-2 py-0.5 text-xs text-red-300 hover:bg-red-950/40"
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                  <input
                    type="text"
                    className="input text-xs"
                    placeholder="Optional critic commentary for this pick…"
                    value={it.commentary}
                    maxLength={1000}
                    onChange={(e) => {
                      const val = e.target.value;
                      setEditItems((prev) =>
                        prev.map((row, i) =>
                          i === idx ? { ...row, commentary: val } : row
                        )
                      );
                    }}
                  />
                </div>
              ))
            )}
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="btn-secondary text-sm"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSaveAll}
              disabled={saving}
              className="btn-primary text-sm disabled:opacity-60"
            >
              {saving ? "Saving..." : "Save Rankings"}
            </button>
          </div>
        </section>
      ) : (
        /* Public / Read-Only Ranked Items View */
        <section className="space-y-3">
          {list.items.length === 0 ? (
            <div className="card px-5 py-10 text-center text-sm text-slate-400">
              No shows have been added to this list yet.
              {canEdit && " Click 'Edit List & Rankings' above to add picks."}
            </div>
          ) : (
            list.items.map((item) => (
              <div
                key={item.id}
                className="card flex flex-wrap items-start gap-4 p-4"
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-blue-500/15 text-base font-extrabold text-blue-400">
                  #{item.rank}
                </div>
                {item.event_poster ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={item.event_poster}
                    alt={item.event_title || "Show poster"}
                    className="h-20 w-14 shrink-0 rounded object-cover border border-slate-700"
                  />
                ) : (
                  <div className="flex h-20 w-14 shrink-0 items-center justify-center rounded border border-slate-700 bg-slate-800 text-xs text-slate-500">
                    🎬
                  </div>
                )}
                <div className="min-w-0 flex-1 space-y-1">
                  <Link
                    href={`/events/${item.event_id}/reviews`}
                    className="text-lg font-bold text-white hover:text-blue-400 hover:underline"
                  >
                    {item.event_title || "Untitled Show"}
                  </Link>
                  {item.commentary && (
                    <p className="text-sm text-slate-300">{item.commentary}</p>
                  )}
                  <div>
                    <Link
                      href={`/events/${item.event_id}/reviews`}
                      className="text-xs font-medium text-blue-400 hover:underline"
                    >
                      View critic &amp; audience reviews →
                    </Link>
                  </div>
                </div>
              </div>
            ))
          )}
        </section>
      )}
    </main>
  );
}
