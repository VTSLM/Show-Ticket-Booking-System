import { describe, expect, it } from "vitest";
import {
  friendlyApiMessage,
  friendlyErrorMessage,
  friendlyFirebaseMessage,
  friendlyNetworkMessage,
} from "@/lib/errorMessages";

describe("error message sanitizers", () => {
  it("maps known Firebase codes and strips raw Firebase internals", () => {
    expect(friendlyFirebaseMessage({ code: "auth/invalid-credential" })).toContain("Incorrect email or password");
    expect(friendlyFirebaseMessage({ code: "auth/wrong-password" })).toContain("Incorrect email or password");
    expect(friendlyFirebaseMessage({ code: "auth/user-not-found" })).toContain("Incorrect email or password");
    expect(friendlyFirebaseMessage({ code: "auth/invalid-email" })).toContain("valid email address");
    expect(friendlyFirebaseMessage({ code: "auth/email-already-in-use" })).toContain("already exists");
    expect(friendlyFirebaseMessage({ code: "auth/weak-password" })).toContain("too weak");
    expect(friendlyFirebaseMessage({ code: "auth/too-many-requests" })).toContain("Too many attempts");
    expect(friendlyFirebaseMessage({ code: "auth/user-disabled" })).toContain("disabled");
    expect(friendlyFirebaseMessage({ code: "auth/account-exists-with-different-credential" })).toContain("different sign-in method");
    expect(friendlyFirebaseMessage({ code: "auth/popup-closed-by-user" })).toContain("cancelled");
    expect(friendlyFirebaseMessage({ code: "auth/popup-blocked" })).toContain("popup");
    expect(friendlyFirebaseMessage({ code: "auth/network-request-failed" })).toContain("internet connection");
    expect(friendlyFirebaseMessage({ code: "auth/requires-recent-login" })).toContain("session has expired");
    expect(friendlyFirebaseMessage({ code: "auth/expired-action-code" })).toContain("expired");
    expect(friendlyFirebaseMessage({ code: "auth/invalid-action-code" })).toContain("invalid or has already been used");

    expect(friendlyFirebaseMessage(new Error("Firebase: Error (auth/unknown)"))).toBe(
      "Something went wrong. Please try again."
    );
    expect(friendlyFirebaseMessage(new Error("something auth/bad"))).toBe(
      "Something went wrong. Please try again."
    );
    expect(friendlyFirebaseMessage(new Error("firebaseError occurred"))).toBe(
      "Something went wrong. Please try again."
    );
    expect(friendlyFirebaseMessage(new Error("Clean message"), "Fallback")).toBe("Fallback");
    expect(friendlyFirebaseMessage("unknown", "Custom fallback")).toBe("Custom fallback");
  });

  it("maps HTTP status codes, 422 payloads, and hides internal details", () => {
    expect(friendlyApiMessage(500, "Traceback: psycopg error")).toBe(
      "Something went wrong on our end. Please try again later."
    );
    expect(friendlyApiMessage(502)).toBe("The server is temporarily unavailable. Please try again later.");
    expect(friendlyApiMessage(503)).toBe("The service is temporarily unavailable. Please try again later.");
    expect(friendlyApiMessage(504)).toBe("The request timed out. Please try again later.");
    expect(friendlyApiMessage(599)).toBe("Something went wrong on our end. Please try again later.");

    expect(friendlyApiMessage(401, "Session expired")).toBe("Your session has expired. Please log in again.");
    expect(friendlyApiMessage(401, "inactivity timeout")).toBe("Your session has expired. Please log in again.");
    expect(friendlyApiMessage(401, "token revoked")).toBe("Your session has expired. Please log in again.");
    expect(friendlyApiMessage(401, "Invalid credential")).toBe("Incorrect email or password. Please try again.");
    expect(friendlyApiMessage(401, "Wrong password")).toBe("Incorrect email or password. Please try again.");
    expect(friendlyApiMessage(401, "Unknown email")).toBe("Incorrect email or password. Please try again.");
    expect(friendlyApiMessage(401)).toBe("Please log in to continue.");
    expect(friendlyApiMessage(403, "Any detail")).toBe("You don't have permission to perform this action.");

    // 422 array variants
    expect(
      friendlyApiMessage(422, [
        null,
        { loc: ["body", "seat_ids"], msg: "too many seats" },
        { loc: ["query"], msg: "missing filter" },
        { msg: 123 },
      ])
    ).toBe("Please check the following: seat ids: too many seats; missing filter");
    expect(friendlyApiMessage(422, [])).toBe(
      "Some of the information provided is invalid. Please check and try again."
    );

    // 422 object variants
    expect(friendlyApiMessage(422, { errors: ["Seat already locked", 42] })).toBe(
      "Please check the following: Seat already locked"
    );
    expect(friendlyApiMessage(422, { errors: { email: "Invalid format" } })).toBe(
      "Please check the following: Invalid format"
    );
    expect(friendlyApiMessage(422, { message: "Show date must be future" })).toBe(
      "Show date must be future"
    );
    expect(friendlyApiMessage(422, { message: "postgres sqlstate 23505" })).toBe(
      "Some of the information provided is invalid. Please check and try again."
    );

    // Raw detail passthrough vs sanitization
    expect(friendlyApiMessage(400, "Ticket already used")).toBe("Ticket already used");
    expect(friendlyApiMessage(400, "Request failed")).toContain("could not be completed");
    expect(friendlyApiMessage(400, "   ")).toContain("could not be completed");
    expect(friendlyApiMessage(404, "Not Found")).toBe("The requested resource was not found.");
    expect(friendlyApiMessage(409)).toContain("conflicts with the current state");
    expect(friendlyApiMessage(429)).toContain("Too many requests");
    expect(friendlyApiMessage(418)).toBe("Something went wrong. Please try again.");

    // Internal leak patterns
    for (const leak of [
      "Internal Server Error",
      "Bad Gateway",
      "Service Unavailable",
      "Gateway Timeout",
      "Forbidden",
      "Unauthorized",
      "Bad Request",
      "Method Not Allowed",
      "OK",
      "Traceback (most recent call last)",
      "database error occurred",
      "postgres connection closed",
      "asyncpg.exceptions.UniqueViolationError",
      "sqlstate 42P01",
      "constraint fk_booking",
      "syntax error at character 12",
      'File "/app/main.py"',
      "TypeError: x is not a function",
      "ReferenceError: y is not defined",
      "SyntaxError: Unexpected token",
      "NetworkError when fetching",
      "Failed to fetch",
      "ECONNREFUSED 127.0.0.1:5432",
      "stack trace follows",
      "boom at lib/api.ts:44",
      "relation bookings does not exist",
      "column used_at does not exist",
      "cannot read properties of undefined",
    ]) {
      expect(friendlyApiMessage(400, leak)).toBe(
        "The request could not be completed. Please check your input and try again."
      );
    }
  });

  it("maps network and generic errors safely", () => {
    expect(friendlyNetworkMessage(new TypeError("Failed to fetch"))).toContain("Unable to connect");
    const abortErr = new Error("aborted");
    abortErr.name = "AbortError";
    expect(friendlyNetworkMessage(abortErr)).toBe("The request was cancelled.");
    expect(friendlyNetworkMessage(new Error("other"))).toBe("Something went wrong. Please try again.");

    expect(friendlyErrorMessage(new Error("Failed to fetch"))).toContain("Unable to connect");
    expect(friendlyErrorMessage(new Error("NetworkError when attempting to fetch resource."))).toContain(
      "Unable to connect"
    );
    expect(friendlyErrorMessage(new Error("Not authenticated"))).toBe("Please log in to continue.");
    expect(friendlyErrorMessage(new Error("Firebase: internal"))).toBe("Something went wrong. Please try again.");
    expect(friendlyErrorMessage(new Error("auth/bad"))).toBe("Something went wrong. Please try again.");
    expect(friendlyErrorMessage(new Error("Not Found"))).toBe("Something went wrong. Please try again.");
    expect(friendlyErrorMessage(new TypeError("bad type"))).toBe("Something went wrong. Please try again.");
    expect(friendlyErrorMessage(new Error("ERR_CODE_99"))).toBe("Something went wrong. Please try again.");
    expect(friendlyErrorMessage(new Error("Seats expired, please pick again"))).toBe(
      "Seats expired, please pick again"
    );
    expect(friendlyErrorMessage({ raw: true }, "Safe fallback")).toBe("Safe fallback");
  });
});
