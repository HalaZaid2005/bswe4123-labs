# Lab Assignment 6: Exam Events for Everyone Who Needs Them

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `messaging.py` — RabbitMQ topic exchange (`university`) and dead-letter exchange/queue configuration.
- `bookings_service.py` — Room Booking Service (port 8001).
- `scheduler_service.py` — Exam Scheduler Service (port 8002) that publishes `exam.scheduled` events upon successful booking.
- `notifier.py` — Consumer 1: sends simulated emails to students (`outbox.log`) with retry logic, DLQ routing, and deduplication (`sent_ids.txt`).
- `timetable_service.py` — Consumer 2: updates the daily exam schedule (`timetable.json`) with idempotency check.
- `peek_dead.py` — Utility script to inspect dead-letter queues.
- `exams.py` & `make_exams_batch.py` & `exams.csv` — Client and 32-exam dataset from Lab Assignment 5.

---

## Commands to Run Everything

Open separate terminals inside `lab6-assignment/` with the virtual environment activated:

**1. Room Booking Service (port 8001):**
```powershell
uvicorn bookings_service:app --port 8001 --no-access-log
```

**2. Exam Scheduler Service (port 8002):**
```powershell
uvicorn scheduler_service:app --port 8002 --no-access-log
```

**3. Notifier Consumer A:**
```powershell
$env:WORKER="A"; $env:NOTIFY_FAIL_RATE="0.3"; python notifier.py
```

**4. Notifier Consumer B:**
```powershell
$env:WORKER="B"; $env:NOTIFY_FAIL_RATE="0.3"; python notifier.py
```

**5. Timetable Consumer:**
```powershell
python timetable_service.py
```

**6. Schedule Batch of Exams (Client):**
```powershell
python exams.py schedule-batch exams.csv
```

---

## Step 4 · Verification & Numbers

### Batch Execution Output (32 Exams)

```text
{'ok': 32, 'replayed': 0, 'rejected': 0, 'unknown': 0} in 5.0 s
```

### Metrics & Counts

- **Emails per Worker:**
  - `Worker A`: **22** emails (processed initially before being stopped halfway).
  - `Worker B`: **8** emails (took over and completed remaining backlog).
- **Dead-Letter Queue (`exam.notifications.dead`):**
  - **`0 message(s)`** (all transient failures succeeded within the 3 allowed retry attempts).
- **Timetable Verification (`timetable.json`):**
  ```text
  Total in timetable: 32 | Unique: 32
  ```
  Every scheduled exam appears in `timetable.json` **exactly once** without any duplicate entries.

---

## Retried Event Log Sample (`notifier.py`)

Under a 30% transient failure rate (`NOTIFY_FAIL_RATE = 0.3`), failed notifications were retried with exponential backoff:

```text
17:16:22 [A] 198c767a attempt 1 failed (mail server not answering); retry in 0.5 s
17:16:23 [A] sent 198c767a to 120200002 (BSWE3311)
```

- **Explanation:** Attempt 1 encountered a temporary failure (`mail server not answering`), backed off for `0.5 s`, and was republished with `x-attempt: 2`. On attempt 2, the mail was sent successfully and acknowledged.

---

## Reliability & Design Highlights

1. **Decoupling (Publish-Subscribe):** The Exam Scheduler answers the client immediately (`5.0 s` total for 32 exams) without waiting for notifications or timetable writes. If RabbitMQ is down, the booking still succeeds and the error is logged.
2. **At-Least-Once Delivery & Competing Consumers:** Both notifiers consume from `exam.notifications` with `prefetch_count=1`. When Worker A was terminated with `Ctrl+C`, its unacked message was returned to RabbitMQ and picked up by Worker B.
3. **Idempotency (No Double Actions):**
   - In `notifier.py`, `sent_ids.txt` prevents duplicate emails if a message is redelivered.
   - In `timetable_service.py`, `seen_message_ids` and exam ID checking prevent duplicate rows in `timetable.json`.