# Lab Assignment 2: A Campus Room Booking Service

- **Name:** Hala Zuhair Zaid

---

## Step 1 · API Design Table

| Method | URI | Request Body | Success Status | Error Status Codes |
| :--- | :--- | :--- | :---: | :--- |
| `POST` | `/rooms` | `{"id", "building", "capacity"}` | `201` | `409` (room id already exists), `422` (invalid data) |
| `GET` | `/rooms` | None | `200` | — |
| `GET` | `/rooms/{room_id}` | None | `200` | `404` (room not found) |
| `PUT` | `/bookings/{booking_id}` | `{"room_id", "day", "start_hour", "end_hour", "purpose"}` | `201` (created)<br>`200` (safe retry) | `404` (unknown room), `409` (time overlap or id conflict), `422` (invalid hours/date/fields) |
| `GET` | `/bookings` | None | `200` | — |
| `GET` | `/bookings/{booking_id}` | None | `200` | `404` (booking not found) |
| `DELETE` | `/bookings/{booking_id}` | None | `204` | `404` (booking not found) |

---

## Step 3 · Output of `test_bookings.py`

```text
=== 1. Rooms: success and error cases ===
POST   /rooms (create B205)                   -> 201 {"id":"B205","building":"Engineering","capacity":30}
POST   /rooms (duplicate B205)                -> 409 {"detail":"Room B205 already exists"}
POST   /rooms (invalid capacity 0)            -> 422 {"detail":[{"type":"greater_than_equal","loc":["body","capacity"],"msg":"Input should be greater than or equal to 1","input":0,"ctx":{"ge":1}}]}
GET    /rooms                                 -> 200 [{"id":"B205","building":"Engineering","capacity":30}]
GET    /rooms/B205                            -> 200 {"id":"B205","building":"Engineering","capacity":30}
GET    /rooms/UNKNOWN                         -> 404 {"detail":"Room UNKNOWN not found"}

=== 2. Bookings: creation and safe retry (Step 4) ===
PUT    /bookings/bk-1 (1st send: 10-12)       -> 201 {"room_id":"B205","day":"2026-11-20","start_hour":10,"end_hour":12,"purpose":"Study group","id":"bk-1"}
PUT    /bookings/bk-1 (2nd retry: 10-12)      -> 200 {"room_id":"B205","day":"2026-11-20","start_hour":10,"end_hour":12,"purpose":"Study group","id":"bk-1"}
GET    /bookings (count should be 1)          -> 200 [{"room_id":"B205","day":"2026-11-20","start_hour":10,"end_hour":12,"purpose":"Study group","id":"bk-1"}]
Total bookings stored after retry: 1

=== 3. Bookings: overlap, touching edge, and error cases ===
PUT    /bookings/bk-1 (same id, diff data)    -> 409 {"detail":"Booking bk-1 already exists with different details"}
PUT    /bookings/bk-2 (overlap 11-13)         -> 409 {"detail":"Room B205 is already booked on 2026-11-20 from 10:00 to 12:00"}
PUT    /bookings/bk-2 (touching 12-13, OK)    -> 201 {"room_id":"B205","day":"2026-11-20","start_hour":12,"end_hour":13,"purpose":"Study group","id":"bk-2"}
PUT    /bookings/bk-3 (unknown room Z999)     -> 404 {"detail":"Room Z999 not found"}
PUT    /bookings/bk-4 (end <= start: 15-13)   -> 422 {"detail":[{"type":"value_error","loc":["body"],"msg":"Value error, end_hour must be greater than start_hour","input":{"room_id":"B205","day":"2026-11-20","start_hour":15,"end_hour":13,"purpose":"Study group"},"ctx":{"error":{}}}]}
PUT    /bookings/bk-5 (hour > 20: 18-22)      -> 422 {"detail":[{"type":"less_than_equal","loc":["body","end_hour"],"msg":"Input should be less than or equal to 20","input":22,"ctx":{"le":20}}]}

=== 4. Read and delete bookings ===
GET    /bookings/bk-1                         -> 200 {"room_id":"B205","day":"2026-11-20","start_hour":10,"end_hour":12,"purpose":"Study group","id":"bk-1"}
GET    /bookings/bk-999 (unknown booking)     -> 404 {"detail":"Booking bk-999 not found"}
DELETE /bookings/bk-2                         -> 204 (no body)
DELETE /bookings/bk-2 (already deleted)       -> 404 {"detail":"Booking bk-2 not found"}
```

---

## Step 4 · Safe Retry (Idempotent Booking Creation)

### Why `POST` Is Unsafe to Retry
If booking creation used `POST /bookings` where the server generates a new ID on every request, a lost reply over the network would cause the client to resend the booking and risk creating a duplicate booking (or getting an unexpected `409` self-overlap error without receiving the original booking ID).

### How Our Design Makes Retries Safe
1. **Client-chosen ID with `PUT /bookings/{booking_id}`:** The client generates a unique `booking_id` (such as `bk-1`) before sending the request and calls `PUT /bookings/bk-1`.
2. **First request:** Because `bk-1` does not exist yet, the server validates the room (`404` if missing) and checks for time overlaps (`409` if overlapping), then stores the booking and responds with **`201 Created`**.
3. **Retried request (same `booking_id` and identical details):** If the reply was lost and the client sends the exact same `PUT /bookings/bk-1` again, the server finds `bk-1` already stored with identical fields. Instead of creating a second booking or failing with an overlap `409`, it leaves the server state unchanged and returns the existing booking with **`200 OK`**.
4. **Accidental ID reuse with different data:** If the same `booking_id` is sent with different room, date, hours, or purpose, the server rejects it with **`409 Conflict`** so an existing booking is never silently corrupted.

### Proof in Output
In Section 2 of the `test_bookings.py` output above:
- First `PUT /bookings/bk-1` returned **`201`**.
- Second `PUT /bookings/bk-1` (exact retry) returned **`200`**.
- `GET /bookings` confirmed **`Total bookings stored after retry: 1`** (only one booking exists).