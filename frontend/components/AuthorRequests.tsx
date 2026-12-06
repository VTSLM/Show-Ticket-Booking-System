"use client";

import { useCallback, useEffect, useState } from "react";
import toast from "react-hot-toast";
import { AuthorRequest, reviewAuthorRequestsApi } from "@/lib/reviewAuthorRequestsApi";

const MAX_LENGTH = 500;

const fmtDateTime = (d: string) =>
  new Date(d).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** Small form under a review: a reader writes a personal request to the author. */
export function RequestAuthorForm({
  reviewId,
  token,
  onSent,
  onCancel,
}: {
  reviewId: string;
  token: string;
  onSent: () => void;
  onCancel: () => void;
}) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!message.trim()) return toast.error("Write a short message for the author");
    setBusy(true);
    try {
      await reviewAuthorRequestsApi.send(token, reviewId, message.trim());
      toast.success("Your request was sent to the author");
      onSent();
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      onSubmit={submit}
      aria-label="Request the author"
      className="mt-3 space-y-3 rounded-lg border border-slate-800 bg-slate-900/60 p-4"
    >
      <p className="text-xs font-semibold uppercase tracking-widest text-slate-400">
        Send a request to the author
      </p>
      <p className="text-xs text-slate-500">
        For example: please hide a spoiler or fix a mistake. The author gets a notification and
        decides. You can send one request per review.
      </p>
      <textarea
        className="input min-h-[80px] text-sm"
        maxLength={MAX_LENGTH}
        placeholder="Write your message"
        aria-label="Message to the author"
        value={message}
        onChange={(e) => setMessage(e.target.value)}
      />
      <div className="flex items-center gap-2">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? "Sending…" : "Send request"}
        </button>
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <span className="ml-auto text-xs text-slate-500">
          {message.length}/{MAX_LENGTH}
        </span>
      </div>
    </form>
  );
}

function RequestRow({
  item,
  token,
  onAnswered,
}: {
  item: AuthorRequest;
  token: string;
  onAnswered: (id: string, status: "resolved" | "declined", reply: string | null) => void;
}) {
  const [reply, setReply] = useState("");
  const [busy, setBusy] = useState(false);

  const answer = async (status: "resolved" | "declined") => {
    setBusy(true);
    try {
      const res = await reviewAuthorRequestsApi.answer(token, item.id, status, reply);
      toast.success(status === "resolved" ? "Marked as done" : "Request declined");
      onAnswered(item.id, status, res.reply);
    } catch (e: any) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-slate-200">{item.requester_name}</span>
        <span className="text-xs text-slate-500">{fmtDateTime(item.created_at)}</span>
      </div>
      <p className="mt-1 whitespace-pre-wrap text-slate-300">{item.message}</p>

      {item.status === "open" ? (
        <div className="mt-3 space-y-2">
          <textarea
            className="input min-h-[60px] text-sm"
            maxLength={MAX_LENGTH}
            placeholder="Add a reply (optional)"
            aria-label="Reply to the reader"
            value={reply}
            onChange={(e) => setReply(e.target.value)}
          />
          <div className="flex gap-2">
            <button className="btn-primary" disabled={busy} onClick={() => answer("resolved")}>
              Mark as done
            </button>
            <button className="btn-secondary" disabled={busy} onClick={() => answer("declined")}>
              Decline
            </button>
          </div>
        </div>
      ) : (
        <p className="mt-2 text-xs text-slate-400">
          {item.status === "resolved" ? "✅ Marked as done" : "🚫 Declined"}
          {item.reply ? `: ${item.reply}` : ""}
        </p>
      )}
    </li>
  );
}

/** For the author of a review: the requests readers sent about it. Hidden when there are none. */
export function AuthorRequestsPanel({ eventId, token }: { eventId: string; token: string | null }) {
  const [items, setItems] = useState<AuthorRequest[]>([]);

  const load = useCallback(async () => {
    if (!token || !eventId) return setItems([]);
    try {
      setItems(await reviewAuthorRequestsApi.forMyReview(token, eventId));
    } catch {
      setItems([]);
    }
  }, [token, eventId]);

  useEffect(() => {
    load();
  }, [load]);

  if (!token || items.length === 0) return null;

  const onAnswered = (id: string, status: "resolved" | "declined", reply: string | null) =>
    setItems((prev) =>
      prev.map((r) =>
        r.id === id ? { ...r, status, reply, responded_at: new Date().toISOString() } : r
      )
    );
  const open = items.filter((r) => r.status === "open").length;

  return (
    <section
      aria-label="Requests about your review"
      className="mt-6 rounded-2xl border border-blue-500/30 bg-blue-500/5 p-4"
    >
      <h3 className="text-sm font-bold text-white">
        Requests about your review {open > 0 && <span className="text-blue-400">({open} open)</span>}
      </h3>
      <ul className="mt-3 space-y-3">
        {items.map((r) => (
          <RequestRow key={r.id} item={r} token={token} onAnswered={onAnswered} />
        ))}
      </ul>
    </section>
  );
}
