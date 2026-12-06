"""
Personal requests to a review's author (see services/review_author_requests.py).

  POST  /api/review-requests/reviews/{review_id}   send a request to the author of a review
  GET   /api/review-requests/events/{event_id}     requests about MY review of this event
  PATCH /api/review-requests/{request_id}          the author answers: resolved or declined
"""
import uuid as uuid_module
from typing import Optional

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from database import get_conn
from dependencies import get_current_user
from services import review_author_requests as service

router = APIRouter(prefix="/api/review-requests", tags=["review-requests"])


class AuthorRequestCreate(BaseModel):
    message: str = Field(..., min_length=1, max_length=service.MESSAGE_MAX)


class AuthorRequestAnswer(BaseModel):
    status: str = Field(..., pattern="^(resolved|declined)$")
    reply: Optional[str] = Field(None, max_length=service.REPLY_MAX)


def _http(err: service.AuthorRequestError) -> HTTPException:
    return HTTPException(status_code=err.status_code, detail=err.detail)


@router.post("/reviews/{review_id}", status_code=status.HTTP_201_CREATED)
async def send_request(
    review_id: uuid_module.UUID,
    body: AuthorRequestCreate,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn),
):
    try:
        return await service.create_request(conn, review_id, current_user, body.message)
    except service.AuthorRequestError as err:
        raise _http(err)


@router.get("/events/{event_id}")
async def requests_about_my_review(
    event_id: uuid_module.UUID,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn),
):
    return await service.list_for_author(conn, current_user["id"], event_id)


@router.patch("/{request_id}")
async def answer_request(
    request_id: uuid_module.UUID,
    body: AuthorRequestAnswer,
    current_user: dict = Depends(get_current_user),
    conn: asyncpg.Connection = Depends(get_conn),
):
    try:
        return await service.respond(conn, request_id, current_user, body.status, body.reply)
    except service.AuthorRequestError as err:
        raise _http(err)
