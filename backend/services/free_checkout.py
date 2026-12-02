import asyncpg
from fastapi import HTTPException

from services.terms_service import check_terms_acceptance, resolve_show_terms


async def confirm_free_booking(conn: asyncpg.Connection, booking_id: str, user_id: str) -> None:
    """Finalize a free booking inside the caller's ticket issuance transaction."""
    booking = await conn.fetchrow(
        """SELECT b.status, b.total_amount, b.show_id,
                  s.status = 'scheduled' AND s.start_time > clock_timestamp() AS show_open,
                  s.terms_and_conditions AS show_terms, e.terms_and_conditions AS event_terms
           FROM bookings b
           JOIN shows s ON s.id = b.show_id
           JOIN events e ON e.id = s.event_id
           WHERE b.id = $1::uuid AND b.user_id = $2::uuid
           FOR UPDATE OF b""",
        booking_id, user_id,
    )
    if not booking:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking["total_amount"] != 0:
        raise HTTPException(status_code=400, detail="Only ₹0 bookings can be confirmed without payment.")
    if booking["status"] == "confirmed":
        return
    if booking["status"] != "pending" or not booking["show_open"]:
        raise HTTPException(status_code=409, detail="This booking is no longer available to confirm.")

    _, terms_hash, _ = resolve_show_terms(booking["show_terms"], booking["event_terms"])
    if not await check_terms_acceptance(conn, user_id, str(booking["show_id"]), terms_hash, booking_id):
        raise HTTPException(status_code=403, detail="Accept the current show terms before confirming this booking.")

    seats = await conn.fetch(
        """SELECT ss.id,
                  ss.payment_booking_id IS NULL AND ss.status = 'locked' AND ss.locked_by = $2::uuid
                  AND ss.locked_until > clock_timestamp() AS held
           FROM booking_seats bs
           JOIN show_seats ss ON ss.id = bs.show_seat_id
           WHERE bs.booking_id = $1::uuid
           ORDER BY ss.id
           FOR UPDATE OF ss""",
        booking_id, user_id,
    )
    if any(not seat["held"] for seat in seats):
        raise HTTPException(status_code=409, detail="Your seat hold expired. Select seats again to book.")
    if seats:
        await conn.execute(
            """UPDATE show_seats
               SET status = 'booked', locked_by = NULL, locked_until = NULL, locked_price = NULL
               WHERE id = ANY($1::uuid[])""",
            [seat["id"] for seat in seats],
        )
    elif not await conn.fetchval(
        "SELECT EXISTS(SELECT 1 FROM booking_zones WHERE booking_id = $1::uuid)",
        booking_id,
    ):
        raise HTTPException(status_code=409, detail="This booking no longer has any tickets reserved.")

    await conn.execute(
        "UPDATE bookings SET status = 'confirmed', updated_at = now() WHERE id = $1::uuid",
        booking_id,
    )
