"""
Personal requests to a review's author.

A reader who has a problem with a public review (a spoiler, a factual mistake)
can send the author a short message. The author is notified, and answers with
"resolved" (they changed the review) or "declined". The reader is notified of
the answer.

Rules
* only public reviews (not drafts, not scheduled ones)
* not on your own review
* one request per reader per review (stops repeat pestering)
* only the author can answer, and only once

Table: review_author_requests (database/migrations/0049_review_author_requests.sql)
"""
import json
from typing import Optional

import asyncpg

MESSAGE_MAX = 500
REPLY_MAX = 500
RESPONSES = ("resolved", "declined")

# Same definition of "public" as routers/reviews.py (alias r = reviews).
_PUBLIC = "(r.is_draft = false AND (r.scheduled_for IS NULL OR r.scheduled_for <= now()))"


class AuthorRequestError(Exception):
    """A rule was broken; the router turns this into an HTTP error."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def _notify(conn: asyncpg.Connection, user_id, event_name: str, payload: dict) -> None:
    await conn.execute(
        """INSERT INTO notifications (user_id, event_name, payload)
           VALUES ($1::uuid, $2, $3::jsonb)""",
        str(user_id), event_name, json.dumps(payload, default=str),
    )


def _clean(text: Optional[str]) -> str:
    return (text or "").strip()


async def create_request(conn: asyncpg.Connection, review_id, requester: dict, message: str) -> dict:
    message = _clean(message)
    if not message:
        raise AuthorRequestError(400, "Please write a short message for the author")
    if len(message) > MESSAGE_MAX:
        raise AuthorRequestError(400, f"Message can be at most {MESSAGE_MAX} characters")

    review = await conn.fetchrow(
        f"""SELECT r.id, r.user_id, r.event_id, e.title AS event_title, {_PUBLIC} AS is_public
            FROM reviews r JOIN events e ON e.id = r.event_id
            WHERE r.id = $1""",
        review_id,
    )
    if not review or not review["is_public"]:
        raise AuthorRequestError(404, "Review not found")
    if review["user_id"] == requester["id"]:
        raise AuthorRequestError(400, "You cannot send a request to yourself")

    async with conn.transaction():
        try:
            row = await conn.fetchrow(
                """INSERT INTO review_author_requests (review_id, requester_id, message)
                   VALUES ($1, $2, $3)
                   RETURNING id, status, created_at""",
                review_id, requester["id"], message,
            )
        except asyncpg.UniqueViolationError:
            raise AuthorRequestError(409, "You have already sent a request for this review")
        await _notify(conn, review["user_id"], "review.author_request", {
            "request_id": row["id"],
            "review_id": review_id,
            "event_id": review["event_id"],
            "event_title": review["event_title"],
            "requester_name": requester.get("name") or "A reader",
            "message": message,
        })
    return {"id": str(row["id"]), "status": row["status"], "created_at": row["created_at"]}


async def list_for_author(conn: asyncpg.Connection, author_id, event_id) -> list:
    """Requests about the current user's own review of this event, newest first."""
    rows = await conn.fetch(
        """SELECT q.id, q.message, q.status, q.reply, q.created_at, q.responded_at,
                  u.name AS requester_name
           FROM review_author_requests q
           JOIN reviews r ON r.id = q.review_id
           JOIN users   u ON u.id = q.requester_id
           WHERE r.user_id = $1 AND r.event_id = $2
           ORDER BY q.created_at DESC""",
        author_id, event_id,
    )
    return [{**dict(r), "id": str(r["id"])} for r in rows]


async def respond(conn: asyncpg.Connection, request_id, author: dict, status: str, reply: Optional[str]) -> dict:
    if status not in RESPONSES:
        raise AuthorRequestError(400, "Status must be 'resolved' or 'declined'")
    reply = _clean(reply)
    if len(reply) > REPLY_MAX:
        raise AuthorRequestError(400, f"Reply can be at most {REPLY_MAX} characters")

    async with conn.transaction():
        req = await conn.fetchrow(
            """SELECT q.id, q.status, q.requester_id, r.id AS review_id, r.user_id AS author_id,
                      r.event_id, e.title AS event_title
               FROM review_author_requests q
               JOIN reviews r ON r.id = q.review_id
               JOIN events  e ON e.id = r.event_id
               WHERE q.id = $1
               FOR UPDATE OF q""",
            request_id,
        )
        # A request that is not about your own review looks like it does not exist.
        if not req or req["author_id"] != author["id"]:
            raise AuthorRequestError(404, "Request not found")
        if req["status"] != "open":
            raise AuthorRequestError(409, "You have already answered this request")

        await conn.execute(
            """UPDATE review_author_requests
               SET status = $2, reply = $3, responded_at = now()
               WHERE id = $1""",
            request_id, status, reply or None,
        )
        await _notify(conn, req["requester_id"], "review.author_request_reply", {
            "request_id": request_id,
            "review_id": req["review_id"],
            "event_id": req["event_id"],
            "event_title": req["event_title"],
            "status": status,
            "reply": reply or None,
            "author_name": author.get("name") or "The author",
        })
    return {"id": str(request_id), "status": status, "reply": reply or None}
