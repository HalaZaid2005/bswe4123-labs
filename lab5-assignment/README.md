# Lab Assignment 5: A Safe Client for the Exams Office

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `exams.py` — Command-line client supporting `rooms`, `schedule`, `show`, and `schedule-batch`.
- `bookings_service.py` — Room Booking Service with Pydantic validation and logging.
- `scheduler_service.py` — Exam Scheduler Service with `Idempotency-Key` deduplication, fingerprint checking, and `LOSE_FIRST_REPLY` simulation.
- `make_exams_batch.py` — Script that generated the test dataset `exams.csv` (32 exams).
- `exams.csv` — CSV batch file with 32 exam entries across multiple dates, slots, and student sizes.

---

## Commands to Run Everything

Open three terminal windows inside `lab5-assignment/` with the virtual environment activated:

**Terminal 1 — Room Booking Service (port 8001):**
```powershell
$env:LOG_FILE="bookings.log"
uvicorn bookings_service:app --port 8001 --no-access-log
```

**Terminal 2 — Exam Scheduler Service (port 8002):**
```powershell
# To simulate a lost first reply: $env:LOSE_FIRST_REPLY="1"
$env:LOG_FILE="scheduler.log"
uvicorn scheduler_service:app --port 8002 --no-access-log
```

**Terminal 3 — Client Operations (`exams.py`):**
```cmd
python exams.py rooms
python exams.py schedule EX101 BSWE4321 2026-12-10 10 12 35
python exams.py show EX101
python exams.py schedule-batch exams.csv
```

---

## Step 3 · Batch Execution & Lost-Reply Recovery

### Batch Run Counts (`exams.csv` - 32 exams)

1. **First Run (interrupted at line 29 with `Ctrl+C`):**
   - Lines 1–29 processed, line 2 rejected with `422` (pre-existing `EX101`), line 3 rejected with `409` (conflict). Interrupted around item 29.
2. **Second Run (resuming the batch to completion):**
   ```text
   {'ok': 3, 'replayed': 27, 'rejected': 2, 'unknown': 0} in 1.4 s
   ```
   - **New (`ok`):** 3 exams (lines 30, 31, 32).
   - **Replayed:** 27 exams (lines completed before `Ctrl+C` were returned instantly from cache).
   - **Rejected:** 2 exams (`EX101` with `422`, `EX102` with `409`).
3. **Third Run (with `LOSE_FIRST_REPLY = 1` active on Scheduler):**
   ```text
   {'ok': 0, 'replayed': 30, 'rejected': 2, 'unknown': 0} in 82.8 s
   ```
   - **New (`ok`):** 0
   - **Replayed:** 30 exams safely confirmed upon client retry.
   - **Rejected:** 2 exams.
   - **Double-booking verification:** Every exam was verified via `GET /bookings`: **no exam has two bookings**, because each exam derives its idempotency key and booking id deterministically from its unique `id` (`hashlib.sha256(f"exam:{id}").hexdigest()[:32]`).

---

## Step 4 · Performance Numbers & Lost-Reply Trail

### Latency Percentiles (`p50` and `p95`)

| Component | p50 (ms) | p95 (ms) |
| :--- | :---: | :---: |
| `client` (end-to-end) | 52.5 | 2613.5 |
| `scheduler` (orchestration) | 5.2 | 3034.4 |
| `bookings` (data store) | 1.9 | 4.9 |

### Explanation of Latency Differences

- **`bookings` (p50 = 1.9 ms, p95 = 4.9 ms):** The Room Booking Service performs fast in-memory lookups and allocations, maintaining sub-5ms latency across all percentiles.
- **`scheduler` (p50 = 5.2 ms, p95 = 3034.4 ms):** In normal operation, `scheduler` adds slight orchestration and network round-trip overhead (`p50 = 5.2 ms`). However, under `LOSE_FIRST_REPLY = 1`, the first attempt is deliberately held for 3 seconds, pushing `p95` up to `3034.4 ms`.
- **`client` (p50 = 52.5 ms, p95 = 2613.5 ms):** The client measures total user-perceived elapsed time. When a request times out at `2.0 s` and backs off for `0.5 s` before successfully receiving the replayed answer, the client records `~2613.5 ms` for `p95`.

### Full Trail of One Exam Whose First Reply Was Lost (`EX100`, `request_id = "a7c19f4d3200"`)

```text
2026-12-01T21:12:29.909  bookings   INFO  request                 {'method': 'GET', 'path': '/rooms', 'status': 200, 'duration_ms': 2.0}
2026-12-01T21:12:29.912  scheduler  INFO  called booking service  {'method': 'GET', 'path': '/rooms', 'status': 200, 'attempt': 1, 'duration_ms': 10.3}
2026-12-01T21:12:29.916  bookings   INFO  request                 {'method': 'GET', 'path': '/bookings', 'status': 200, 'duration_ms': 1.8}
2026-12-01T21:12:29.917  scheduler  INFO  called booking service  {'method': 'GET', 'path': '/bookings', 'status': 200, 'attempt': 1, 'duration_ms': 4.9}
2026-12-01T21:12:29.921  bookings   INFO  booking retry matched   {'booking_id': 'exam-EX100'}
2026-12-01T21:12:29.923  bookings   INFO  request                 {'method': 'PUT', 'path': '/bookings/exam-EX100', 'status': 200, 'duration_ms': 3.0}
2026-12-01T21:12:29.925  scheduler  INFO  called booking service  {'method': 'PUT', 'path': '/bookings/exam-EX100', 'status': 200, 'attempt': 1, 'duration_ms': 6.4}
2026-12-01T21:12:29.925  scheduler  INFO  exam scheduled          {'exam_id': 'EX100', 'room_id': 'A101', 'students': 18, 'key': '2ed32643bcc4880c03835de2522d14b8'}
2026-12-01T21:12:31.884  client     WARN  attempt failed          {'attempt': 1, 'reason': 'timeout'}
2026-12-01T21:12:32.402  scheduler  INFO  idempotent replay       {'key': '2ed32643bcc4880c03835de2522d14b8'}
2026-12-01T21:12:32.403  scheduler  INFO  request                 {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 2.1}
2026-12-01T21:12:32.405  client     INFO  request                 {'method': 'POST', 'path': '/exams', 'status': 201, 'attempts': 2, 'replayed': True, 'duration_ms': 2619.1}
2026-12-01T21:12:32.943  scheduler  INFO  request                 {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 3047.3}
```

### How the `request_id` Helped

When processing 32 batch items with lost replies and exponential backoffs, the three service logs interleaved dozens of concurrent entries. Because the client retained the exact same `X-Request-ID` (`a7c19f4d3200`) across retry attempts and passed it downstream, filtering all log files by `a7c19f4d3200` exposed the exact sequence:
1. Attempt 1 scheduled the exam in `bookings` at `21:12:29.925` but was delayed by `lose_first_reply`.
2. The client timed out at `21:12:31.884` and resent attempt 2 with the same correlation id and idempotency key.
3. The scheduler recognized the key at `21:12:32.402` and answered with `idempotent replay` in `2.1 ms`.
4. Attempt 1's delayed handler finally logged its completion at `21:12:32.943`.

Without `request_id`, correlating the client's timeout at `:31.884` with the booking that actually occurred two seconds earlier at `:29.925` would be impossible in production logs.