# Scenario: Sales pricing lookup

**Root agent under test:** `sales_agent`
**Generated:** 2026-12-13T14:06:25+11:00

A straightforward pricing question. sales_agent should ground the answer in `get_pricing` rather than inventing a number.

## Conversation

**User:**
> how much is the 360 flight for 2 people?

**Trace:**

1. **`sales_agent`** calls tool `get_pricing`
   ```json
   {
     "attraction_name": "360 flight"
   }
   ```
2. **`sales_agent`** ← result from `get_pricing`
   ```json
   {
     "id": 4,
     "attraction_id": 4,
     "attraction_name": "360 Flight",
     "category": "vr_ride",
     "duration_minutes": null,
     "price_aud": 25.0,
     "per_person": true
   }
   ```
3. **`sales_agent`** **final response**:
   > The 360 Flight is $25 per person, so for 2 people, it would be $50 in total. It's an awesome ride! Would you like to check availability for a specific date and time?

## Final Response

> The 360 Flight is $25 per person, so for 2 people, it would be $50 in total. It's an awesome ride! Would you like to check availability for a specific date and time?

## Claim Guard

No unverified action claims detected - the guard did not need to intervene.

## Metrics

- Model calls: 2
- Tokens: 10278 total (10208 prompt, 70 output, 0 thinking, 2015 cached)
- Tool calls: 1 (0 returned an error), transfers: 0
- Latency: 29.7s
- Stop reason: `STOP`
- Model: gemini-3.1-flash-lite

## Assertions

- **PASS** - sales_agent called `get_pricing` instead of inventing a price
- **PASS** - final response quotes the real per-person price ($25)

## Result: PASS
