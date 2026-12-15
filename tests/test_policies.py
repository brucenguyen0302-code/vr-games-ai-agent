"""The sales prompt said "never invent policies: always read them from
tools", but there was no policy tool and no policy data. Asked "can I bring
a cake?", the agent had nothing to read and made a rule up ("no outside
cake"), and in the same run "walk-ins are okay".

Now get_venue_policies returns the venue's written rules, and says plainly
that anything not covered must go to the owner. The seed holds only rules
the project already states (hours; refunds are the owner's call). It
deliberately has no rule about food, walk-ins or ages: those are the
owner's to write.
"""

import sqlite3

from mcp_server import server


def test_policies_come_from_the_database(venue_db) -> None:
    result = server.get_venue_policies()

    topics = {p["topic"] for p in result["policies"]}
    assert {"opening_hours", "refunds_and_complaints"} <= topics
    hours = next(p["policy"] for p in result["policies"] if p["topic"] == "opening_hours")
    assert "every day" in hours and "9:00" in hours


def test_anything_not_covered_goes_to_the_owner(venue_db) -> None:
    rule = server.get_venue_policies()["not_covered"]

    assert "flag_for_owner_review" in rule
    assert "guess" in rule.lower()


def test_seed_has_no_rule_the_owner_has_not_written(venue_db) -> None:
    text = " ".join(p["policy"].lower() for p in server.get_venue_policies()["policies"])

    for word in ("cake", "food", "walk-in", "age"):
        assert word not in text, word


def test_an_older_database_without_the_table_still_answers(venue_db) -> None:
    conn = sqlite3.connect(venue_db)
    conn.execute("DROP TABLE policies")
    conn.commit()
    conn.close()

    result = server.get_venue_policies()

    # Opening hours come from mcp_server/venue_hours.py, so they are still there.
    assert [p["topic"] for p in result["policies"]] == ["opening_hours"]
    assert "flag_for_owner_review" in result["not_covered"]


def test_sales_agent_can_read_policies_and_is_told_to() -> None:
    from agents.sales_agent import agent as sales

    toolset = sales.create_sales_agent().tools[0]
    assert "get_venue_policies" in toolset.tool_filter
    assert "get_venue_policies" in sales.INSTRUCTION
