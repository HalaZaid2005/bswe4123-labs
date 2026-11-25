# Lab Assignment 3: The Exam Scheduler Service

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `bookings_service.py` — Room Booking Service (from Lab Assignment 2, extended with `BOOKINGS_DELAY` middleware and preloaded rooms `A101`, `B205`, `C301`).
- `scheduler_service.py` — Exam Scheduler Service (reads env config, picks the smallest free room, retries transient failures with exponential backoff, never retries `404`/`409`).

---

## How to Run Both Services

Open two terminals inside `lab3-assignment/` with the virtual environment activated:

**Terminal 1 — Room Booking Service (port 8001):**
```powershell
# Optional delay in seconds (default 0):
# PowerShell: $env:BOOKINGS_DELAY="0"   |   CMD: set BOOKINGS_DELAY=0
uvicorn bookings_service:app --port 8001
```

**Terminal 2 — Exam Scheduler Service (port 8002):**
```powershell
# Optional environment configuration (defaults shown):
$env:BOOKING_URL="http://127.0.0.1:8001"
$env:BOOKING_TIMEOUT="2.0"
$env:MAX_RETRIES="3"
uvicorn scheduler_service:app --port 8002
```

Check active configuration via `GET http://127.0.0.1:8002/config`.

---

## Step 3 · Retry Test Log & Safe-Retry Explanation

### Retry Log (Stopping and Restarting `bookings_service` During a Request)

With `$env:MAX_RETRIES="4"`, `bookings_service` (port `8001`) was stopped, `POST /exams` was sent for exam `EX203` (`30` students), and `bookings_service` was restarted while retrying:

```text
[retry] GET /rooms failed (timeout after 2.0s); waiting 0.5s before attempt 2/5...
[retry] GET /rooms failed (timeout after 2.0s); waiting 1.0s before attempt 3/5...
[retry] GET /rooms failed (timeout after 2.0s); waiting 2.0s before attempt 4/5...
[ok] GET /rooms succeeded on attempt 4 -> 200
INFO:     127.0.0.1:52163 - "POST /exams HTTP/1.1" 201 Created
```

Response received by the client:
```text
201 {"exam_id":"EX203","course_code":"BSWE4321","students":30,"booked_room":{"id":"B205","building":"Engineering","capacity":40},"booking":{"room_id":"B205","day":"2026-12-10","start_hour":14,"end_hour":16,"purpose":"Exam BSWE4321 (EX203)","id":"exam-EX203"}}
```

### Why the Booking Request Is Safe to Retry (and Why `404`/`409` Are Never Retried)

- **Safe to retry (`PUT` with client-chosen ID):** The scheduler uses `PUT /bookings/exam-{exam.id}` (e.g., `exam-EX203`), where the booking ID is deterministically chosen by the scheduler before sending the request. If the Room Booking Service saves the booking and crashes or times out before sending its reply, retrying the exact same `PUT /bookings/exam-EX203` request hits the idempotency check in `bookings_service.py`: it recognizes the existing identical booking and returns `200 OK` instead of creating a second booking or raising an overlap `409`. In addition, the scheduler checks `GET /bookings` first and reuses the existing booking if `exam-{exam.id}` already exists.
- **Why `404` and `409` are never retried:** Errors `404` (unknown room) and `409` (no free room large enough / time conflict) are permanent logic/state errors rather than temporary network failures. Retrying them immediately produces the exact same error and wastes time, whereas timeouts, connection errors, and `5xx` responses are transient and may succeed once the downstream service restarts or recovers.

---

## Step 4 · Delay vs. Timeout Combinations and Trade-off

Each test sent `POST /exams` (`25` students) with `MAX_RETRIES = 2`:

| Combination | `BOOKINGS_DELAY` (s) | `BOOKING_TIMEOUT` (s) | `MAX_RETRIES` | Status Code | Response Time (s) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Combo 1 | 0.0 | 1.0 | 2 | `201` | 0.31 s |
| Combo 2 | 1.5 | 1.0 | 2 | `503` | 4.77 s |
| Combo 3 | 1.5 | 3.0 | 2 | `201` | 4.76 s |

### Trade-off Explanation

- **Combo 1 (`0.0 s` delay, `1.0 s` timeout):** When the Room Booking Service is healthy and fast, `POST /exams` completes immediately in **`0.31 s`** with **`201`**.
- **Combo 2 (`1.5 s` delay, `1.0 s` timeout):** Because the timeout (`1.0 s`) is shorter than the downstream delay (`1.5 s`), every attempt times out before getting a reply. Retrying (`2` retries with `0.5 s` and `1.0 s` backoff) cannot fix a consistently slow service—the client still ends up waiting **`4.77 s`** only to receive **`503 Service Unavailable`**.
- **Combo 3 (`1.5 s` delay, `3.0 s` timeout):** Increasing the timeout above the delay (`3.0 s > 1.5 s`) allows all three HTTP calls (`GET /rooms`, `GET /bookings`, `PUT /bookings/...`) to finish on the first try in **`4.76 s`** with **`201 Created`**.
- **The core trade-off:** A **short timeout** fails fast when the booking service is genuinely dead and protects the scheduler from tying up resources for long periods, but it falsely rejects slow-but-working requests (and retries only add wasted delay). A **longer timeout** tolerates slow responses and increases success rate during high load, at the cost of making callers wait much longer before discovering a truly hung downstream service.