# Lab Assignment 4: Making the Exam Scheduler Observable

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `observability.py` — Shared middleware and helpers for `X-Request-ID`, structured JSON logging, and one unified error envelope (`{"error": {"status", "message", "request_id"}}`).
- `bookings_service.py` — Observable Room Booking Service with Pydantic edge validation, `BOOKINGS_DELAY`, and `BOOKINGS_FAIL_RATE`.
- `scheduler_service.py` — Observable Exam Scheduler Service with Pydantic edge validation, `X-Request-ID` propagation across calls and retries, exponential backoff retry logging, and clear `502`/`503`/`504` responses.
- `send_exams.py` — Client script to send 50 exam requests and analyze `bookings.log` and `scheduler.log`.

---

## Commands to Run Everything

Open three terminals inside `lab4-assignment/` with the virtual environment activated:

**Terminal 1 — Room Booking Service (port 8001):**
```powershell
$env:BOOKINGS_FAIL_RATE="0.3"
$env:LOG_FILE="bookings.log"
uvicorn bookings_service:app --port 8001 --no-access-log
```

**Terminal 2 — Exam Scheduler Service (port 8002):**
```powershell
$env:BOOKING_URL="http://127.0.0.1:8001"
$env:BOOKING_TIMEOUT="2.0"
$env:MAX_RETRIES="3"
$env:LOG_FILE="scheduler.log"
uvicorn scheduler_service:app --port 8002 --no-access-log
```

**Terminal 3 — Send 50 Exam Requests and Analyze the Logs:**
```cmd
python send_exams.py
python send_exams.py --analyze
```

---

## Step 3 · Six Tested Situations

| # | Situation Tested | Status Code | What the Exams Office Should Do Next |
| :---: | :--- | :---: | :--- |
| 1 | Valid exam with an available room (`EX101`, 35 students → booked `B205`) | `201` | Done: record the confirmed booking ID (`exam-EX101`) and room (`B205`). |
| 2 | No free room large enough (`EX102`, 120 students > max room capacity 80) | `409` | Do not retry as-is; choose a different day/time, split into two rooms, or add a larger room. |
| 3 | Invalid input with 5 errors at once (bad `id`, lowercase `course_code`, past `day`, `end_hour <= start_hour`, `0` students) | `422` | Do not retry as-is; read `error.details`, fix all listed fields, and submit again. |
| 4 | Room Booking Service crashes with `500` on every attempt (`BOOKINGS_FAIL_RATE = 1.0`) | `502` | Report the upstream failure with the `request_id` to IT, and retry later (safe because booking uses `PUT` with `exam-{id}`). |
| 5 | Room Booking Service is stopped/unreachable (with timeout above OS connect-refusal delay) | `503` | The Booking Service is down; wait until it is restarted and retry later. |
| 6 | Room Booking Service is too slow (`BOOKINGS_DELAY = 3.0` > `BOOKING_TIMEOUT = 2.0`) | `504` | The Booking Service did not answer in time; retry later with backoff or check why it is overloaded. |

---

## Step 4 · 50 Exam Requests with `BOOKINGS_FAIL_RATE = 0.3`

### Summary Numbers (from `bookings.log` and `scheduler.log`)

```text
Total POST /exams requests : 50
Status counts              : {201: 48, 502: 2}
Succeeded after retry      : 28
POST /exams p50            : 516.2 ms
POST /exams p95            : 3760.0 ms
```

- **Requests that succeeded only after a retry:** **`28`** out of `48` successful requests (while `2` requests failed all `4` attempts and returned `502`).
- **`POST /exams` latency:** **`p50 = 516.2 ms`**, **`p95 = 3760.0 ms`**.

### Full Trail Across Both Services (`request_id = "22662a3bac59"`)

```text
2026-12-01T19:07:29.214  bookings   ERROR   unhandled error              {'error': 'RuntimeError: simulated bug in the Room Booking Service'}
2026-12-01T19:07:29.214  bookings   INFO    request                      {'method': 'GET', 'path': '/rooms', 'status': 500, 'duration_ms': 0.6}
2026-12-01T19:07:29.215  scheduler  WARNING retrying booking service     {'method': 'GET', 'path': '/rooms', 'attempt': 1, 'wait_s': 0.5, 'reason': 'HTTP 500'}
2026-12-01T19:07:29.723  bookings   INFO    request                      {'method': 'GET', 'path': '/rooms', 'status': 200, 'duration_ms': 5.1}
2026-12-01T19:07:29.725  scheduler  INFO    called booking service       {'method': 'GET', 'path': '/rooms', 'status': 200, 'attempt': 2, 'duration_ms': 8.7}
2026-12-01T19:07:29.728  bookings   INFO    request                      {'method': 'GET', 'path': '/bookings', 'status': 200, 'duration_ms': 1.4}
2026-12-01T19:07:29.731  scheduler  INFO    called booking service       {'method': 'GET', 'path': '/bookings', 'status': 200, 'attempt': 1, 'duration_ms': 5.5}
2026-12-01T19:07:29.734  bookings   INFO    booking created              {'booking_id': 'exam-EX100', 'room_id': 'A101'}
2026-12-01T19:07:29.736  bookings   INFO    request                      {'method': 'PUT', 'path': '/bookings/exam-EX100', 'status': 201, 'duration_ms': 3.1}
2026-12-01T19:07:29.737  scheduler  INFO    called booking service       {'method': 'PUT', 'path': '/bookings/exam-EX100', 'status': 201, 'attempt': 1, 'duration_ms': 5.4}
2026-12-01T19:07:29.737  scheduler  INFO    exam scheduled               {'exam_id': 'EX100', 'room_id': 'A101', 'students': 15}
2026-12-01T19:07:29.738  scheduler  INFO    request                      {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 537.6}
```

### How the `request_id` Helped

With 50 exam requests and multiple retries happening, `bookings.log` and `scheduler.log` contain hundreds of interleaved JSON lines. Because `scheduler_service` propagated the exact same `X-Request-ID` (`22662a3bac59`) on every HTTP call and every retry, filtering both log files by that single ID revealed the complete story in time order: the first `GET /rooms` crashed with a `RuntimeError` (`500`) inside `bookings`, `scheduler` logged the retry (`attempt: 1`, `wait_s: 0.5`, `reason: HTTP 500`), attempt 2 succeeded (`200`), and `EX100` was then booked into `A101` (`201`) in `537.6 ms`. Without `request_id`, linking a failed attempt and its successful retry across two separate service logs would be nearly impossible.