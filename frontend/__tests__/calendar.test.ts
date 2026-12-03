import { describe, expect, it, vi } from "vitest";
import {
  bookingToCalendarEvent,
  buildIcs,
  downloadIcs,
  googleCalendarUrl,
} from "@/lib/calendar";

describe("calendar helpers", () => {
  it("returns null when start_time is missing or invalid", () => {
    expect(bookingToCalendarEvent(null, "bkg-1")).toBeNull();
    expect(bookingToCalendarEvent(undefined, "bkg-1")).toBeNull();
    expect(bookingToCalendarEvent({}, "bkg-1")).toBeNull();
    expect(bookingToCalendarEvent({ start_time: "not-a-date" }, "bkg-1")).toBeNull();
  });

  it("uses explicit end_time when valid and after start_time", () => {
    const ev = bookingToCalendarEvent(
      {
        event_title: "Coldplay Live",
        start_time: "2026-12-10T14:00:00Z",
        end_time: "2026-12-10T17:30:00Z",
        venue_name: "Narendra Modi Stadium",
        screen_name: "Main Arena",
        address: "Motera",
        city: "Ahmedabad",
        seats_info: [
          { row_label: "A", seat_number: 1 },
          { row_label: undefined, seat_number: 2 },
          { row_label: "B", seat_number: undefined },
          { row_label: "", seat_number: "" },
        ],
      },
      "abcd1234-5678-90ef"
    );

    expect(ev).not.toBeNull();
    expect(ev!.title).toBe("Coldplay Live");
    expect(ev!.start.toISOString()).toBe("2026-12-10T14:00:00.000Z");
    expect(ev!.end.toISOString()).toBe("2026-12-10T17:30:00.000Z");
    expect(ev!.location).toBe("Narendra Modi Stadium - Main Arena, Motera, Ahmedabad");
    expect(ev!.description).toBe(
      "Booking ID: ABCD1234\nSeats: A1, 2, B\nShow your TicketFlow ticket (QR code) at the entrance."
    );
    expect(ev!.uid).toBe("abcd1234-5678-90ef@ticketflow");
  });

  it("falls back to duration_minutes or default 180 minutes when end_time is invalid, equal, or <= start", () => {
    const withDuration = bookingToCalendarEvent(
      {
        start_time: "2026-12-10T14:00:00Z",
        end_time: "2026-12-10T14:00:00Z",
        duration_minutes: 90,
      },
      "bkg-99"
    );
    expect(withDuration!.end.toISOString()).toBe("2026-12-10T15:30:00.000Z");
    expect(withDuration!.title).toBe("TicketFlow booking");
    expect(withDuration!.location).toBe("");
    expect(withDuration!.description).toBe(
      "Booking ID: BKG-99\nShow your TicketFlow ticket (QR code) at the entrance."
    );

    const invalidEnd = bookingToCalendarEvent(
      {
        start_time: "2026-12-10T14:00:00Z",
        end_time: "bad-end",
        duration_minutes: 0,
      },
      "bkg-100"
    );
    expect(invalidEnd!.end.toISOString()).toBe("2026-12-10T17:00:00.000Z");

    const earlierEnd = bookingToCalendarEvent(
      {
        start_time: "2026-12-10T14:00:00Z",
        end_time: "2026-12-10T13:00:00Z",
        duration_minutes: -10,
      },
      "bkg-101"
    );
    expect(earlierEnd!.end.toISOString()).toBe("2026-12-10T17:00:00.000Z");
  });

  it("builds Google Calendar template URL and valid folded ICS output with 2-hour alarm", () => {
    const ev = {
      title: "Inception; Special, Edition\\Test",
      start: new Date("2026-12-10T14:00:00Z"),
      end: new Date("2026-12-10T16:30:00Z"),
      location: "PVR Icon, Ahmedabad",
      description: "Row A1\nBring ID\r\nGate 2",
      uid: "id-1@ticketflow",
    };

    const url = googleCalendarUrl(ev);
    expect(url).toContain("https://calendar.google.com/calendar/render?");
    expect(url).toContain("action=TEMPLATE");
    expect(url).toContain("dates=20261210T140000Z%2F20261210T163000Z");
    expect(url).toContain("details=Row+A1");
    expect(url).toContain("location=PVR+Icon");

    const minimalUrl = googleCalendarUrl({
      title: "Show",
      start: ev.start,
      end: ev.end,
      uid: "u2",
    });
    expect(minimalUrl).toContain("details=&");
    expect(minimalUrl).toContain("location=");

    const ics = buildIcs(ev);
    expect(ics).toContain("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//TicketFlow//Booking//EN\r\n");
    expect(ics).toContain("CALSCALE:GREGORIAN\r\nMETHOD:PUBLISH\r\nBEGIN:VEVENT\r\n");
    expect(ics).toContain("UID:id-1@ticketflow\r\n");
    expect(ics).toContain("DTSTART:20261210T140000Z\r\nDTEND:20261210T163000Z\r\n");
    expect(ics).toContain("TRIGGER:-PT2H\r\nACTION:DISPLAY\r\n");
    expect(ics).toContain("SUMMARY:Inception\\; Special\\, Edition\\\\Test\r\n");
    expect(ics).toContain("LOCATION:PVR Icon\\, Ahmedabad\r\n");
    expect(ics).toContain("DESCRIPTION:Row A1\\nBring ID\\nGate 2\r\n");
    expect(ics).toContain("DESCRIPTION:Inception\\; Special\\, Edition\\\\Test starts in 2 hours\r\n");
    expect(ics).toContain("END:VALARM\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n");
    expect(ics.endsWith("\r\n")).toBe(true);

    // Boundary: exactly 73 chars should NOT fold; 74 chars SHOULD fold
    const boundaryLineTitle = "A".repeat(65); // "SUMMARY:" (8) + 65 = 73 chars
    const noFoldIcs = buildIcs({ ...ev, title: boundaryLineTitle, location: "", description: "" });
    expect(noFoldIcs).toContain(`SUMMARY:${boundaryLineTitle}\r\n`);
    expect(noFoldIcs).not.toContain("\r\n \r\n");
    expect(noFoldIcs).not.toContain("LOCATION:");
    expect(noFoldIcs).not.toContain("DESCRIPTION:Row");

    const foldTitle = "B".repeat(66); // "SUMMARY:" (8) + 66 = 74 chars
    const foldedIcs = buildIcs({ ...ev, title: foldTitle, location: "", description: "" });
    expect(foldedIcs).toContain(`SUMMARY:${"B".repeat(65)}\r\n B\r\n`);
  });

  it("downloads an ICS blob using DOM anchor element and revokes object URL", () => {
    const click = vi.fn();
    const remove = vi.fn();
    const anchor = { href: "", download: "", click, remove };
    const appendChild = vi.fn();
    const createElement = vi.fn(() => anchor);
    const createObjectURL = vi.fn((_blob: Blob) => "blob:ticketflow-1");
    const revokeObjectURL = vi.fn();

    vi.stubGlobal("document", { createElement, body: { appendChild } });
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });

    try {
      downloadIcs({
        title: "Concert",
        start: new Date("2026-12-10T14:00:00Z"),
        end: new Date("2026-12-10T16:00:00Z"),
        uid: "dl-1",
      });
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      const blobArg = createObjectURL.mock.calls[0][0] as Blob;
      expect(blobArg.type).toBe("text/calendar;charset=utf-8");
      expect(createElement).toHaveBeenCalledWith("a");
      expect(anchor.href).toBe("blob:ticketflow-1");
      expect(anchor.download).toBe("ticketflow-booking.ics");
      expect(appendChild).toHaveBeenCalledWith(anchor);
      expect(click).toHaveBeenCalledTimes(1);
      expect(remove).toHaveBeenCalledTimes(1);
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:ticketflow-1");
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
