// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

const toastSuccess = vi.fn();
const toastError = vi.fn();
vi.mock("react-hot-toast", () => ({
  default: { success: (...a: unknown[]) => toastSuccess(...a), error: (...a: unknown[]) => toastError(...a) },
}));

import { reviewAuthorRequestsApi } from "@/lib/reviewAuthorRequestsApi";
import { AuthorRequestsPanel, RequestAuthorForm } from "@/components/AuthorRequests";

const fetchMock = vi.fn();

function reply(body: unknown, status = 200) {
  fetchMock.mockResolvedValueOnce({ ok: status < 400, status, json: async () => body });
}

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  cleanup();
  fetchMock.mockReset();
  toastSuccess.mockReset();
  toastError.mockReset();
  vi.unstubAllGlobals();
});

describe("reviewAuthorRequestsApi", () => {
  it("sends a request to a review's author", async () => {
    reply({ id: "q1", status: "open" });
    await reviewAuthorRequestsApi.send("tok", "rev-1", "Please hide the spoiler");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/review-requests\/reviews\/rev-1$/);
    expect(init.method).toBe("POST");
    expect(init.headers.Authorization).toBe("Bearer tok");
    expect(JSON.parse(init.body)).toEqual({ message: "Please hide the spoiler" });
  });

  it("lists the requests about my review", async () => {
    reply([]);
    await reviewAuthorRequestsApi.forMyReview("tok", "ev-1");
    expect(fetchMock.mock.calls[0][0]).toMatch(/\/api\/review-requests\/events\/ev-1$/);
  });

  it("answers a request, with an empty reply sent as null", async () => {
    reply({ id: "q1", status: "declined", reply: null });
    await reviewAuthorRequestsApi.answer("tok", "q1", "declined", "   ");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/api\/review-requests\/q1$/);
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ status: "declined", reply: null });
  });

  it("turns a server error into a readable message", async () => {
    reply({ detail: "You have already sent a request for this review" }, 409);
    await expect(reviewAuthorRequestsApi.send("tok", "rev-1", "again")).rejects.toThrow(
      /already sent a request/i
    );
  });

  it("turns a network failure into a readable message", async () => {
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await expect(reviewAuthorRequestsApi.forMyReview("tok", "ev-1")).rejects.toThrow();
  });
});

describe("RequestAuthorForm", () => {
  it("will not send an empty message", () => {
    const onSent = vi.fn();
    render(<RequestAuthorForm reviewId="rev-1" token="tok" onSent={onSent} onCancel={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /send request/i }));
    expect(toastError).toHaveBeenCalledWith(expect.stringMatching(/short message/i));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onSent).not.toHaveBeenCalled();
  });

  it("sends the message and tells the page it was sent", async () => {
    reply({ id: "q1", status: "open" });
    const onSent = vi.fn();
    render(<RequestAuthorForm reviewId="rev-1" token="tok" onSent={onSent} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/message to the author/i), { target: { value: " Hide the spoiler " } });
    fireEvent.click(screen.getByRole("button", { name: /send request/i }));
    await waitFor(() => expect(onSent).toHaveBeenCalled());
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ message: "Hide the spoiler" });
    expect(toastSuccess).toHaveBeenCalled();
  });

  it("shows the server's reason when the request is refused", async () => {
    reply({ detail: "You have already sent a request for this review" }, 409);
    const onSent = vi.fn();
    render(<RequestAuthorForm reviewId="rev-1" token="tok" onSent={onSent} onCancel={vi.fn()} />);
    fireEvent.change(screen.getByLabelText(/message to the author/i), { target: { value: "again" } });
    fireEvent.click(screen.getByRole("button", { name: /send request/i }));
    await waitFor(() => expect(toastError).toHaveBeenCalled());
    expect(onSent).not.toHaveBeenCalled();
  });

  it("cancel closes the form without sending", () => {
    const onCancel = vi.fn();
    render(<RequestAuthorForm reviewId="rev-1" token="tok" onSent={vi.fn()} onCancel={onCancel} />);
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    expect(onCancel).toHaveBeenCalled();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("AuthorRequestsPanel", () => {
  const open = {
    id: "q1", requester_name: "Riya", message: "Please hide the spoiler", status: "open",
    reply: null, created_at: "2026-12-05T10:00:00Z", responded_at: null,
  };

  it("shows nothing when nobody sent a request", async () => {
    reply([]);
    const { container } = render(<AuthorRequestsPanel eventId="ev-1" token="tok" />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(container.innerHTML).toBe("");
  });

  it("shows nothing and calls nothing when logged out", () => {
    const { container } = render(<AuthorRequestsPanel eventId="ev-1" token={null} />);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(container.innerHTML).toBe("");
  });

  it("lets the author mark a request as done", async () => {
    reply([open]);
    render(<AuthorRequestsPanel eventId="ev-1" token="tok" />);
    expect(await screen.findByText("Please hide the spoiler")).toBeTruthy();
    expect(screen.getByText(/1 open/)).toBeTruthy();

    reply({ id: "q1", status: "resolved", reply: "Done" });
    fireEvent.change(screen.getByLabelText(/reply to the reader/i), { target: { value: "Done" } });
    fireEvent.click(screen.getByRole("button", { name: /mark as done/i }));

    await screen.findByText(/Marked as done: Done/);
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ status: "resolved", reply: "Done" });
    expect(screen.queryByRole("button", { name: /mark as done/i })).toBeNull();
  });

  it("lets the author decline", async () => {
    reply([open]);
    render(<AuthorRequestsPanel eventId="ev-1" token="tok" />);
    await screen.findByText("Please hide the spoiler");
    reply({ id: "q1", status: "declined", reply: null });
    fireEvent.click(screen.getByRole("button", { name: /decline/i }));
    await screen.findByText(/Declined/);
  });

  it("shows an answered request without the buttons", async () => {
    reply([{ ...open, status: "declined", reply: "It is my opinion", responded_at: "2026-12-05T11:00:00Z" }]);
    render(<AuthorRequestsPanel eventId="ev-1" token="tok" />);
    await screen.findByText(/Declined: It is my opinion/);
    expect(screen.queryByRole("button", { name: /decline/i })).toBeNull();
  });
});
