"""moderate_content checks that every dollar amount in a caption or DM reply
comes from the pricing table, so an agent cannot invent prices.

The check only knew per-person prices. A correct total such as "$50 for two
on 360 Flight" ($25 x 2) was rejected, so the sales agent could not quote a
group total in a DM draft. A total is fine when create_booking could charge
exactly that amount: one price times a party size the attraction allows.
"""

from mcp_server import server


def _price_issues(text: str) -> list[str]:
    return [i for i in server.moderate_content(text)["issues"] if "pricing table" in i]


def test_per_person_price_is_accepted(venue_db) -> None:
    assert _price_issues("360 Flight is $25 per person.") == []


def test_group_total_create_booking_could_charge_is_accepted(venue_db) -> None:
    # 360 Flight: $25 per person, capacity 2.
    assert _price_issues("That's $50 for two of you on 360 Flight.") == []
    # VYBOX Large Booth, 60 min: $30 per person, capacity 8.
    assert _price_issues("Eight friends for an hour in the large booth comes to $240.") == []


def test_invented_price_is_still_rejected(venue_db) -> None:
    issues = _price_issues("Car Racing is only $13 today!")

    assert len(issues) == 1
    assert "$13" in issues[0]


def test_total_beyond_any_capacity_is_rejected(venue_db) -> None:
    # The largest bookable total is $30 x 8 = $240.
    assert len(_price_issues("Book the whole venue for $9000.")) == 1


def test_dm_draft_with_a_group_total_is_saved(venue_db) -> None:
    result = server.draft_instagram_dm_reply(
        thread_id="thread_1", message_text="Hi! 360 Flight for two is $50 in total. See you soon!"
    )

    assert "error" not in result, result
    assert result["status"] == "pending_approval"
