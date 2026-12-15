"""Owner tab section: pending bookings with Confirm and Cancel buttons.

Kept out of app.py so that file stays small. The decisions themselves live
in mcp_server/owner_bookings.py, which no agent can call.
"""

from __future__ import annotations

import gradio as gr

from mcp_server import owner_bookings


def refresh() -> list[list]:
    return [
        [
            b["id"], b["start_datetime"].replace("T", " ")[:16], b["attraction_name"],
            b["party_size"], b["total_price_aud"], b["customer_name"], b["contact"],
        ]
        for b in owner_bookings.list_pending()
    ]


def on_row_select(evt: gr.SelectData) -> int | None:
    """Clicking a booking row fills in its ID."""
    row = evt.row_value
    if evt.index is None or not row:
        return None
    return int(row[0])


def confirm_action(booking_id: float | None) -> str:
    if not booking_id:
        return "⚠️ Click a booking row or enter its ID first."
    result = owner_bookings.confirm(int(booking_id))
    return f"⚠️ {result['error']}" if "error" in result else f"✅ Booking {int(booking_id)} confirmed."


def cancel_action(booking_id: float | None) -> str:
    if not booking_id:
        return "⚠️ Click a booking row or enter its ID first."
    result = owner_bookings.cancel(int(booking_id))
    return f"⚠️ {result['error']}" if "error" in result else f"🗑️ Booking {int(booking_id)} cancelled."


def build_section(demo: gr.Blocks) -> None:
    """Render the section inside the Owner tab and wire its events."""
    gr.Markdown(
        "### Bookings waiting for confirmation\n"
        "sales_agent books a slot as pending. It is confirmed only when you confirm it here."
    )
    refresh_btn = gr.Button("🔄 Refresh bookings")
    table = gr.Dataframe(
        headers=["Booking ID", "Start (Sydney time)", "Attraction", "People", "Total ($)", "Customer", "Contact"],
        datatype=["number", "str", "str", "number", "number", "str", "str"],
        interactive=False,
        wrap=True,
        label="Pending bookings",
    )
    booking_id = gr.Number(label="Booking ID (click a row, or type it)", precision=0)
    with gr.Row():
        confirm_btn = gr.Button("✅ Confirm booking", variant="primary")
        cancel_btn = gr.Button("🗑️ Cancel booking", variant="stop")
    status = gr.Markdown("")

    refresh_btn.click(refresh, outputs=[table])
    table.select(on_row_select, outputs=[booking_id])
    demo.load(refresh, outputs=[table])
    confirm_btn.click(confirm_action, inputs=[booking_id], outputs=[status]).then(refresh, outputs=[table])
    cancel_btn.click(cancel_action, inputs=[booking_id], outputs=[status]).then(refresh, outputs=[table])
