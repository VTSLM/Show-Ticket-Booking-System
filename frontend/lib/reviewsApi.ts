import { friendlyApiMessage, friendlyNetworkMessage } from "./errorMessages";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export type RatingScale = "out_of_5" | "out_of_10" | "percentage";

export function formatCriticRating(
  rating: number,
  scale?: RatingScale | null,
  displayRating?: number | null
): { primary: string; normalized: string | null } {
  const effectiveScale = scale || "out_of_10";
  const raw = displayRating ?? rating;
  if (effectiveScale === "out_of_5") {
    return {
      primary: `${Number(raw).toFixed(1)}/5`,
      normalized: `${rating.toFixed(1)}/10`,
    };
  }
  if (effectiveScale === "percentage") {
    return {
      primary: `${Math.round(Number(raw))}%`,
      normalized: `${rating.toFixed(1)}/10`,
    };
  }
  return {
    primary: `${rating.toFixed(1)}/10`,
    normalized: null,
  };
}

export interface ReviewAuthor {
  id: string;
  name: string;
  email: string;
  role: string;
  is_verified: boolean;
  publication?: string | null;
  avatar_url?: string | null;
  bio?: string | null;
}

export interface ReviewComment {
  id: string;
  review_id: string;
  user_id: string;
  content: string;
  is_pinned: boolean;
  created_at: string;
  author_name: string;
  author_avatar?: string | null;
  is_critic: boolean;
  parent_comment_id?: string | null; // set on replies
  is_review_author?: boolean; // commenter wrote the review
}

export interface Review {
  id: string;
  event_id: string;
  user_id: string;
  rating: number;
  rating_scale?: RatingScale;
  display_rating?: number;
  headline: string;
  content: string;
  sections?: Record<string, string> | null;
  media_url?: string | null;
  is_spoiler: boolean;
  is_draft: boolean;
  version: number;
  published_at: string;
  updated_at: string;
  author: ReviewAuthor;
  upvotes_count: number;
  has_upvoted: boolean;
  has_reported?: boolean; // current user already reported this review
  is_verified_attendee?: boolean; // review written after the reviewer's show ended
  is_verified_pending?: boolean; // has a ticket, but the review was written before the show
  watched_at?: string | null; // start time of the show the reviewer booked
  watched_venue?: string | null;
  watched_city?: string | null;
  comments_count: number;
  comments: ReviewComment[];
  versions_count: number;
  views_count?: number;
  shares_count?: number;
  scheduled_for?: string | null;
}

export interface CriticReviewAnalyticsItem {
  id: string;
  event_id: string;
  event_title: string;
  headline: string;
  rating: number;
  rating_scale: RatingScale;
  display_rating: number;
  status: "published" | "draft" | "scheduled";
  published_at: string;
  scheduled_for?: string | null;
  views_count: number;
  upvotes_count: number;
  shares_count: number;
  comments_count: number;
}

export interface CriticAnalytics {
  total_reviews: number;
  published_count: number;
  draft_count: number;
  scheduled_count: number;
  total_views: number;
  total_upvotes: number;
  total_shares: number;
  total_comments: number;
  average_rating: number;
  reviews: CriticReviewAnalyticsItem[];
}

export interface CriticListItem {
  id: string;
  event_id: string;
  event_title?: string | null;
  event_poster?: string | null;
  rank: number;
  commentary?: string | null;
}

export interface CriticList {
  id: string;
  user_id: string;
  title: string;
  description?: string | null;
  is_published: boolean;
  published_at?: string | null;
  created_at: string;
  updated_at: string;
  author_name?: string | null;
  author_publication?: string | null;
  items: CriticListItem[];
}

export interface TopRatedByCriticsItem {
  event_id: string;
  event_title: string;
  event_poster?: string | null;
  average_critic_score: number;
  critic_fresh_percentage: number;
  total_critic_reviews: number;
}

export interface CriticEventOption {
  id: string;
  title: string;
  poster_url?: string | null;
  genre?: string | null;
  event_type?: string | null;
}

export interface Aggregates {
  average_critic_score: number;
  critic_fresh_percentage: number;
  total_critic_reviews: number;
  average_user_score: number;
  user_fresh_percentage: number;
  total_user_reviews: number;
}

export interface EventReviews {
  event_id: string;
  aggregates: Aggregates;
  reviews: Review[];
}

export interface AiReviewSummary {
  event_id: string;
  cached: boolean;
  generated_at: string;
  review_count: number;
  audience_rating: number;
  critic_rating: number;
  overall_rating: number;
  audience_summary: string;
  critic_summary: string;
  overall_summary: string;
  audience_liked: string[];
  audience_disliked: string[];
  critic_liked: string[];
  critic_disliked: string[];
}

export interface CriticProfile {
  id: string;
  name: string;
  publication?: string | null;
  avatar_url?: string | null;
  bio?: string | null;
  role: string;
  total_reviews: number;
  average_rating: number;
  fresh_percentage: number;
  rating_history: Record<string, number>;
  reviews: {
    id: string;
    event_id: string;
    event_title: string;
    event_poster?: string | null;
    event_genre?: string | null;
    rating: number;
    rating_scale?: RatingScale;
    display_rating?: number;
    headline: string;
    content: string;
    sections?: Record<string, string> | null;
    media_url?: string | null;
    is_spoiler: boolean;
    published_at: string;
    upvotes_count: number;
  }[];
}

export interface MyReview {
  id: string;
  rating: number;
  rating_scale?: RatingScale;
  display_rating?: number;
  headline: string;
  content: string;
  sections?: Record<string, string> | null;
  media_url?: string | null;
  is_spoiler: boolean;
  is_draft: boolean;
  version: number;
  scheduled_for: string | null;
  is_scheduled: boolean; // true while the review is waiting for its publish time
}

export type ReportReason = "spam" | "abusive" | "spoiler" | "off_topic" | "other";

export interface ReportedReview {
  review_id: string;
  event_id: string;
  event_title: string;
  author_name: string;
  rating: number;
  headline: string;
  content: string;
  is_spoiler: boolean;
  is_public: boolean;
  latest_report_at: string;
  open_count: number;
  reports: {
    id: string;
    reason: ReportReason;
    details: string | null;
    status: "open" | "dismissed" | "reviewed";
    reporter_name: string;
    created_at: string;
  }[];
}

export type SortBy = "newest" | "highest" | "lowest" | "helpful";
export type Audience = "all" | "critics" | "audience";

async function request<T>(
  path: string,
  opts: { method?: string; token?: string | null; body?: unknown } = {}
): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (opts.token) headers["Authorization"] = `Bearer ${opts.token}`;

  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/reviews${path}`, {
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

export const reviewsApi = {
  aiSummary(eventId: string) {
    return request<AiReviewSummary>(`/events/${eventId}/ai-summary`);
  },

  forEvent(
    eventId: string,
    opts: { audience?: Audience; sortBy?: SortBy; token?: string | null } = {}
  ) {
    const params = new URLSearchParams();
    if (opts.audience === "critics") params.set("critic_only", "true");
    if (opts.audience === "audience") params.set("audience_only", "true");
    params.set("sort_by", opts.sortBy || "newest");
    return request<EventReviews>(`/events/${eventId}?${params}`, { token: opts.token });
  },

  mine(token: string, eventId: string) {
    return request<{ review: MyReview | null }>(`/events/${eventId}/mine`, { token });
  },

  submit(
    token: string,
    body: {
      event_id: string;
      rating?: number;
      rating_scale?: RatingScale;
      display_rating?: number;
      headline: string;
      content: string;
      sections?: Record<string, string> | null;
      media_url?: string | null;
      is_spoiler?: boolean;
      scheduled_for?: string | null; // ISO date-time; omit to publish now
      is_draft?: boolean; // save as a private draft instead of publishing
    }
  ) {
    return request<Review>("", { method: "POST", token, body });
  },

  update(
    token: string,
    reviewId: string,
    body: {
      rating?: number;
      rating_scale?: RatingScale;
      display_rating?: number;
      headline?: string;
      content?: string;
      sections?: Record<string, string> | null;
      media_url?: string | null;
      is_spoiler?: boolean;
      scheduled_for?: string | null; // reschedule (only while still scheduled)
      publish_now?: boolean; // publish a draft / scheduled review immediately
      is_draft?: boolean; // keep as draft, or move a scheduled review back to draft
    }
  ) {
    return request<Review>(`/${reviewId}`, { method: "PATCH", token, body });
  },

  criticProfile(criticId: string) {
    return request<CriticProfile>(`/critics/${criticId}`);
  },

  criticAnalytics(token: string) {
    return request<CriticAnalytics>("/critic/analytics", { token });
  },

  recordView(reviewId: string) {
    return request<{ views_count: number }>(`/${reviewId}/view`, { method: "POST" });
  },

  recordShare(reviewId: string) {
    return request<{ shares_count: number }>(`/${reviewId}/share`, { method: "POST" });
  },

  topRatedByCritics(limit = 20) {
    return request<TopRatedByCriticsItem[]>(`/critics/top-rated?limit=${limit}`);
  },

  listEventsForLists() {
    return request<CriticEventOption[]>("/critics/events");
  },

  criticLists(opts: { mine?: boolean; token?: string | null } = {}) {
    const qs = opts.mine ? "?mine=true" : "";
    return request<CriticList[]>(`/critics/lists${qs}`, { token: opts.token });
  },

  criticList(listId: string, token?: string | null) {
    return request<CriticList>(`/critics/lists/${listId}`, { token });
  },

  createCriticList(token: string, body: { title: string; description?: string }) {
    return request<CriticList>("/critics/lists", { method: "POST", token, body });
  },

  updateCriticList(
    token: string,
    listId: string,
    body: { title?: string; description?: string; is_published?: boolean }
  ) {
    return request<CriticList>(`/critics/lists/${listId}`, {
      method: "PATCH",
      token,
      body,
    });
  },

  deleteCriticList(token: string, listId: string) {
    return request<{ deleted: boolean }>(`/critics/lists/${listId}`, {
      method: "DELETE",
      token,
    });
  },

  setCriticListItems(
    token: string,
    listId: string,
    items: { event_id: string; rank: number; commentary?: string }[]
  ) {
    return request<CriticList>(`/critics/lists/${listId}/items`, {
      method: "PUT",
      token,
      body: items,
    });
  },

  remove(token: string, reviewId: string) {
    return request<{ deleted: boolean }>(`/${reviewId}`, { method: "DELETE", token });
  },

  toggleUpvote(token: string, reviewId: string) {
    return request<{ upvoted: boolean; upvotes_count: number }>(
      `/${reviewId}/upvote`,
      { method: "POST", token }
    );
  },

  comment(token: string, reviewId: string, content: string, parentCommentId?: string) {
    return request<ReviewComment>(`/${reviewId}/comments`, {
      method: "POST",
      token,
      body: parentCommentId
        ? { content, parent_comment_id: parentCommentId }
        : { content },
    });
  },

  report(token: string, reviewId: string, reason: ReportReason, details?: string) {
    return request<{ reported: boolean }>(`/${reviewId}/report`, {
      method: "POST",
      token,
      body: details?.trim() ? { reason, details: details.trim() } : { reason },
    });
  },

  // Manager / admin only
  reports(token: string, status: "open" | "all" = "open") {
    return request<{ items: ReportedReview[] }>(`/reports?status=${status}`, { token });
  },

  resolveReports(token: string, reviewId: string, status: "dismissed" | "reviewed") {
    return request<{ updated: number; status: string }>(`/reports/${reviewId}`, {
      method: "PATCH",
      token,
      body: { status },
    });
  },
};
