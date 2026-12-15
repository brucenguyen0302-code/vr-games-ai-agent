"""The owner confirms or cancels bookings. These are not agent tools.

create_booking stores every new booking as 'pending'. Only a person turns
it into 'confirmed' or 'cancelled', from the Owner tab (owner_bookings_ui.py).
Nothing here is registered with the MCP server, so no agent can call it,
the same way only the owner can send a DM draft.
"""

from __future__ import annotations

from mcp_server import server


def list_pending() -> list[dict]:
    """Pending bookings, soonest first, with the customer's details."""
    conn = server._get_connection()
    try:
        rows = conn.execute(
            """
            SELECT b.id, b.customer_name, b.contact, a.name AS attraction_name,
                   b.start_datetime, b.duration_minutes, b.party_size, b.total_price_aud
            FROM   bookings b
            JOIN   attractions a ON a.id = b.attraction_id
            WHERE  b.status = 'pending'
            ORDER  BY b.start_datetime ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _decide(booking_id: int, to_status: str, from_statuses: tuple[str, ...]) -> dict:
    conn = server._get_connection()
    try:
        row = conn.execute("SELECT status FROM bookings WHERE id = ?", (booking_id,)).fetchone()
        if row is None:
            return {"error": f"Booking {booking_id} not found."}
        if row["status"] not in from_statuses:
            return {"error": f"Booking {booking_id} is '{row['status']}', so it cannot be {to_status}."}
        placeholders = ", ".join("?" for _ in from_statuses)
        cur = conn.execute(
            f"UPDATE bookings SET status = ? WHERE id = ? AND status IN ({placeholders})",
            (to_status, booking_id, *from_statuses),
        )
        if cur.rowcount != 1:  # decided by someone else in the meantime
            conn.rollback()
            return {"error": f"Booking {booking_id} was already decided."}
        conn.commit()
        return {"id": booking_id, "status": to_status}
    finally:
        conn.close()


def confirm(booking_id: int) -> dict:
    """pending -> confirmed."""
    return _decide(booking_id, "confirmed", ("pending",))


def cancel(booking_id: int) -> dict:
    """pending or confirmed -> cancelled. A cancelled booking frees its slot."""
    return _decide(booking_id, "cancelled", ("pending", "confirmed"))
