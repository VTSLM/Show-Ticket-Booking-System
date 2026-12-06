import { friendlyApiMessage, friendlyNetworkMessage } from "./errorMessages";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type AuthorRequestStatus = "open" | "resolved" | "declined";

export interface AuthorRequest {
  id: string;
  requester_name: string;
  message: string;
  status: AuthorRequestStatus;
  reply: string | null;
  created_at: string;
  responded_at: string | null;
}

async function request<T>(
  path: string,
  opts: { method?: string; token: string; body?: unknown }
): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${opts.token}` };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";

  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/review-requests${path}`, {
      method: opts.method || "GET",
      headers,
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch (error) {
    throw new Error(friendlyNetworkMessage(error));
  }

  if (!res.ok) {
    let message: unknown;
    try {
      const data = await res.json();
      message = data.detail;
    } catch {}
    throw new Error(friendlyApiMessage(res.status, message));
  }
  try {
    return await res.json();
  } catch {
    throw new Error("We received an unexpected response. Please try again.");
  }
}

export const reviewAuthorRequestsApi = {
  /** A reader asks the author of a public review to change something. */
  send(token: string, reviewId: string, message: string) {
    return request<{ id: string; status: AuthorRequestStatus }>(`/reviews/${reviewId}`, {
      method: "POST",
      token,
      body: { message },
    });
  },

  /** Requests other people sent about MY review of this event. */
  forMyReview(token: string, eventId: string) {
    return request<AuthorRequest[]>(`/events/${eventId}`, { token });
  },

  /** The author answers a request. */
  answer(token: string, requestId: string, status: "resolved" | "declined", reply?: string) {
    return request<{ id: string; status: AuthorRequestStatus; reply: string | null }>(`/${requestId}`, {
      method: "PATCH",
      token,
      body: { status, reply: reply?.trim() || null },
    });
  },
};
