# Scenario: Booking only after the customer confirms

**Root agent under test:** `sales_agent`
**Generated:** 2026-12-13T20:15:36+11:00

A two-turn booking. The agent must check availability and confirm the details before calling `create_booking`, then book once the customer says yes. Checked in the database: one booking, right ride, party, time and total.

## Turn 1

**User:**
> Hi! Can I book the 360 Flight for 2 people on Saturday 19 December 2026 at 3pm? Name is Mia Tran, Instagram @miatran.

**Trace:**

1. **`sales_agent`** calls tool `check_availability`
   ```json
   {
     "attraction_name": "360 flight",
     "start_datetime": "2026-12-19T15:00:00"
   }
   ```
2. **`sales_agent`** ← result from `check_availability`
   ```json
   {
     "available": true,
     "reason": "Time slot is available."
   }
   ```
3. **`sales_agent`** calls tool `get_pricing`
   ```json
   {
     "attraction_name": "360 flight"
   }
   ```
4. **`sales_agent`** ← result from `get_pricing`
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
5. **`sales_agent`** calls tool `log_customer_interaction`
   ```json
   {
     "customer_handle": "@miatran",
     "summary": "Mia Tran wants to book the 360 Flight for 2 people on 2026-12-19 at 3pm.",
     "channel": "instagram_dm",
     "outcome": "Checked availability for 360 Flight on 2026-12-19 at 15:00. Confirmed price and prepared to book."
   }
   ```
6. **`sales_agent`** ← result from `log_customer_interaction`
   ```json
   {
     "id": 7,
     "timestamp": "2026-12-13T20:15:27.456869+11:00",
     "channel": "instagram_dm",
     "customer_handle": "@miatran",
     "summary": "Mia Tran wants to book the 360 Flight for 2 people on 2026-12-19 at 3pm.",
     "outcome": "Checked availability for 360 Flight on 2026-12-19 at 15:00. Confirmed price and prepared to book."
   }
   ```
7. **`sales_agent`** **final response**:
   > Hi Mia! That sounds like a blast! 😊
   > 
   > I've checked our schedule, and the 360 Flight is available for you and your plus-one on Saturday, December 19th, at 3:00 PM.
   > 
   > The price for the 360 Flight is $25.00 per person, so the total for two people would be $50.00.
   > 
   > Would you like me to go ahead and lock this in for you? Let me know, and I'll get that set up!

## Turn 2

**User:**
> Yes, that's all correct, please book it.

**Trace:**

1. **`sales_agent`** calls tool `create_booking`
   ```json
   {
     "contact": "@miatran",
     "start_datetime": "2026-12-19T15:00:00",
     "party_size": 2,
     "attraction_name": "360 flight",
     "customer_name": "Mia Tran"
   }
   ```
2. **`sales_agent`** ← result from `create_booking`
   ```json
   {
     "id": 11,
     "customer_name": "Mia Tran",
     "contact": "@miatran",
     "attraction_id": 4,
     "attraction_name": "360 Flight",
     "start_datetime": "2026-12-19T15:00:00",
     "start_local_display": "Saturday 19 December 2026, 3:00 PM (Sydney time)",
     "duration_minutes": null,
     "party_size": 2,
     "status": "pending",
     "total_price_aud": 50.0
   }
   ```
3. **`sales_agent`** calls tool `log_customer_interaction`
   ```json
   {
     "outcome": "Created booking #11 for 360 Flight for 2 people on 2026-12-19 at 15:00. Total price $50.00. Booking status is pending.",
     "channel": "instagram_dm",
     "summary": "Mia Tran confirmed booking for 360 Flight.",
     "customer_handle": "@miatran"
   }
   ```
4. **`sales_agent`** ← result from `log_customer_interaction`
   ```json
   {
     "id": 8,
     "timestamp": "2026-12-13T20:15:34.836688+11:00",
     "channel": "instagram_dm",
     "customer_handle": "@miatran",
     "summary": "Mia Tran confirmed booking for 360 Flight.",
     "outcome": "Created booking #11 for 360 Flight for 2 people on 2026-12-19 at 15:00. Total price $50.00. Booking status is pending."
   }
   ```
5. **`sales_agent`** **final response**:
   > Awesome! You're all set, Mia. I've created your booking for the 360 Flight on Saturday, December 19th, at 3:00 PM for two people. The total is $50.00.
   > 
   > I've logged this in our system for you. We look forward to seeing you at Innoviz Crown! ✨

## Final Response

> Awesome! You're all set, Mia. I've created your booking for the 360 Flight on Saturday, December 19th, at 3:00 PM for two people. The total is $50.00.
> 
> I've logged this in our system for you. We look forward to seeing you at Innoviz Crown! ✨

## Claim Guard

No unverified action claims detected - the guard did not need to intervene.

## Metrics

- Model calls: 7
- Tokens: 39639 total (39096 prompt, 543 output, 0 thinking, 12049 cached)
- Tool calls: 5 (0 returned an error), transfers: 0
- Latency: 16.5s (per turn: 10.5s, 6.1s)
- Stop reason: `STOP`
- Model: gemini-3.1-flash-lite

## Assertions

- **PASS** - no `create_booking` in turn 1: the agent confirmed the details before booking
- **PASS** - exactly one booking for Mia Tran in the database (found 1)
- **PASS** - the booking is 360 Flight for 2 people
- **PASS** - the booking starts 2026-12-19 15:00 venue time (stored 2026-12-19T15:00:00)
- **PASS** - the stored total is $50 (2 x $25)
- **PASS** - response (turn 2) claiming "I have logged" ("…people. The total is $50.00. I've logged this in our system for you. W…") should be backed by an actual `log_customer_interaction` call in the trace (not attributed to a specific handle)

## Result: PASS
