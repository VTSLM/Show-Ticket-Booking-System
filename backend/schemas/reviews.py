"""
TicketFlow — Pydantic Schemas for Critics & Reviews Module
"""
from typing import Optional, List, Dict, Literal
from datetime import datetime
from pydantic import BaseModel, Field, field_validator, model_validator
import uuid as uuid_module


RatingScale = Literal["out_of_5", "out_of_10", "percentage"]


def normalize_rating(scale: RatingScale, value: float) -> tuple[float, float]:
    """Validate `value` against `scale` and return `(normalized_10, display_rating)`."""
    if scale == "out_of_5":
        if value < 0.5 or value > 5.0:
            raise ValueError("Rating for 'out_of_5' scale must be between 0.5 and 5.0")
        display = round(float(value), 1)
        normalized = max(1.0, min(10.0, round(display * 2.0, 1)))
        return normalized, display
    if scale == "percentage":
        if value < 0.0 or value > 100.0:
            raise ValueError("Rating for 'percentage' scale must be between 0 and 100")
        display = round(float(value), 1)
        normalized = max(1.0, min(10.0, round(display / 10.0, 1)))
        return normalized, display
    if value < 1.0 or value > 10.0:
        raise ValueError("Rating for 'out_of_10' scale must be between 1.0 and 10.0")
    display = round(float(value), 1)
    return display, display


class ReviewAuthor(BaseModel):
    id: str
    name: str
    email: str
    role: str = "customer"
    is_verified: bool = False
    publication: Optional[str] = None
    avatar_url: Optional[str] = None
    bio: Optional[str] = None


class CommentOut(BaseModel):
    id: str
    review_id: str
    user_id: str
    content: str
    is_pinned: bool = False
    created_at: datetime
    author_name: str
    author_avatar: Optional[str] = None
    is_critic: bool = False
    parent_comment_id: Optional[str] = None   # set on replies, None on top-level comments
    is_review_author: bool = False            # True when the commenter wrote the review


class CommentCreate(BaseModel):
    content: str = Field(min_length=1, max_length=1000)
    parent_comment_id: Optional[uuid_module.UUID] = None   # reply to this comment

    @field_validator("content")
    @classmethod
    def clean_text(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Comment cannot be blank")
        return v


class ReviewVersionOut(BaseModel):
    id: str
    review_id: str
    version_number: int
    rating: float
    rating_scale: RatingScale = "out_of_10"
    display_rating: Optional[float] = None
    headline: str
    content: str
    sections_json: Optional[Dict[str, str]] = None
    is_spoiler: bool
    change_summary: Optional[str] = None
    created_at: datetime


class ReviewBase(BaseModel):
    rating: Optional[float] = Field(default=None, description="Normalized score on 1.0 to 10.0 scale")
    rating_scale: RatingScale = Field(default="out_of_10", description="Critic rating scale format (FR-08)")
    display_rating: Optional[float] = Field(default=None, description="Score in the chosen rating_scale")
    headline: str = Field(min_length=3, max_length=255, description="One-line summary or verdict (FR-11)")
    content: str = Field(min_length=10, description="Full critique body")
    sections: Optional[Dict[str, str]] = None  # Story, Direction, Performances, etc. (FR-09)
    media_url: Optional[str] = None            # Trailer/Clip link (FR-14)
    is_spoiler: bool = False                   # Spoiler flag (FR-12)
    is_draft: bool = False                     # Draft state (FR-02)
    scheduled_for: Optional[datetime] = None   # Scheduled publish date (FR-03)

    @model_validator(mode="after")
    def validate_and_normalize_rating(self):
        raw = self.display_rating if self.display_rating is not None else self.rating
        if raw is None:
            raise ValueError("rating or display_rating is required")
        normalized, display = normalize_rating(self.rating_scale, float(raw))
        self.rating = normalized
        self.display_rating = display
        return self


class CreateReviewRequest(ReviewBase):
    event_id: uuid_module.UUID


class UpdateReviewRequest(BaseModel):
    rating: Optional[float] = None
    rating_scale: Optional[RatingScale] = None
    display_rating: Optional[float] = None
    headline: Optional[str] = Field(None, min_length=3, max_length=255)
    content: Optional[str] = Field(None, min_length=10)
    sections: Optional[Dict[str, str]] = None
    media_url: Optional[str] = None
    is_spoiler: Optional[bool] = None
    is_draft: Optional[bool] = None
    scheduled_for: Optional[datetime] = None   # reschedule (only while still scheduled)
    publish_now: Optional[bool] = None         # publish a scheduled review immediately
    change_summary: Optional[str] = None


class ReviewOut(ReviewBase):
    rating: float
    id: str
    event_id: str
    user_id: str
    version: int
    published_at: datetime
    updated_at: datetime
    author: ReviewAuthor
    upvotes_count: int = 0
    has_upvoted: bool = False
    has_reported: bool = False            # current user already reported this review
    is_verified_attendee: bool = False    # review written after the reviewer's show ended
    is_verified_pending: bool = False     # has a ticket but the review predates the show
    watched_at: Optional[datetime] = None     # start time of the show the reviewer booked
    watched_venue: Optional[str] = None       # venue name of that show
    watched_city: Optional[str] = None        # venue city of that show
    comments_count: int = 0
    comments: List[CommentOut] = Field(default_factory=list)
    versions_count: int = 0
    views_count: int = 0
    shares_count: int = 0


class MovieAggregatesOut(BaseModel):
    average_critic_score: float = 0.0
    critic_fresh_percentage: int = 0
    total_critic_reviews: int = 0
    average_user_score: float = 0.0
    user_fresh_percentage: int = 0
    total_user_reviews: int = 0


class EventReviewsResponse(BaseModel):
    event_id: str
    aggregates: MovieAggregatesOut
    reviews: List[ReviewOut]


class CriticProfileOut(BaseModel):
    id: str
    name: str
    publication: Optional[str] = None
    avatar_url: Optional[str] = None
    bio: Optional[str] = None
    role: str = "critic"
    total_reviews: int = 0
    average_rating: float = 0.0
    fresh_percentage: int = 0
    rating_history: Dict[str, int] = Field(default_factory=dict)
    reviews: List[dict] = Field(default_factory=list)


class CriticReviewAnalyticsItem(BaseModel):
    id: str
    event_id: str
    event_title: str
    headline: str
    rating: float
    rating_scale: RatingScale = "out_of_10"
    display_rating: float
    status: Literal["published", "draft", "scheduled"]
    published_at: datetime
    scheduled_for: Optional[datetime] = None
    views_count: int = 0
    upvotes_count: int = 0
    shares_count: int = 0
    comments_count: int = 0


class CriticAnalyticsOut(BaseModel):
    total_reviews: int = 0
    published_count: int = 0
    draft_count: int = 0
    scheduled_count: int = 0
    total_views: int = 0
    total_upvotes: int = 0
    total_shares: int = 0
    total_comments: int = 0
    average_rating: float = 0.0
    reviews: List[CriticReviewAnalyticsItem] = Field(default_factory=list)


# ── FR-23  Critic Ranked Lists ──────────────────────────────────────────────

class CriticListCreate(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    description: Optional[str] = Field(None, max_length=2000)


class CriticListUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, max_length=255)
    description: Optional[str] = Field(None, max_length=2000)
    is_published: Optional[bool] = None


class CriticListItemCreate(BaseModel):
    event_id: uuid_module.UUID
    rank: int = Field(ge=1)
    commentary: Optional[str] = Field(None, max_length=1000)


class CriticListItemOut(BaseModel):
    id: str
    event_id: str
    event_title: Optional[str] = None
    event_poster: Optional[str] = None
    rank: int
    commentary: Optional[str] = None


class CriticListOut(BaseModel):
    id: str
    user_id: str
    title: str
    description: Optional[str] = None
    is_published: bool = False
    published_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    author_name: Optional[str] = None
    author_publication: Optional[str] = None
    items: List[CriticListItemOut] = Field(default_factory=list)


class TopRatedByCriticsItem(BaseModel):
    event_id: str
    event_title: str
    event_poster: Optional[str] = None
    average_critic_score: float = 0.0
    critic_fresh_percentage: int = 0
    total_critic_reviews: int = 0
