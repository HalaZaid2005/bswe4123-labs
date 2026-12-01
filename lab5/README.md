# Lab 5: Building a Client for a Distributed Service

- **Name:** Hala Zuhair Zaid

---

## Part C · Read the Code Questions (`uni.py`)

1. **Which operations does `call` retry? Why is a `POST` without a key never retried, unless you force it?**
   `call` retries safe/idempotent methods (`GET`, `PUT`, `DELETE`), or any request that includes an `Idempotency-Key` header (or when `force_retry=True`). A standard `POST` without a key is not idempotent by definition; if a network reply is lost and the client naively retried `POST`, the server might process the action a second time (e.g. charging a payment or creating duplicate resources).
2. **Why does the client keep the same `X-Request-ID` and the same `Idempotency-Key` on every attempt?**
   - Keeping the same `X-Request-ID` links all retry attempts together so engineers can trace the entire retry lifecycle as one coherent operation across all microservice logs.
   - Keeping the same `Idempotency-Key` tells the downstream service that this is an exact retry of a previously attempted operation, allowing the service to return the cached response rather than repeating the side-effect.
3. **When no answer arrives, the client prints "the outcome is UNKNOWN". Why not "failed"?**
   Because of the two-generals / lost-reply problem: a timeout only proves that the client did not receive a response within the deadline. The server may have successfully received the request, processed the enrollment, and committed it before the network dropped the reply. Stating "failed" would be factually false and might mislead the user into re-submitting an unsafe request.

---

## Experiment 1 · The Client, End to End

### Client Commands and Output

```text
python uni.py add-course BSWE4321 "Distributed Software Systems" 2 40
-> OK 200 course BSWE4321 saved [request 956653b044f1]

python uni.py add-course bswe "x" 9 0
-> X 422 The request is not valid [request bc89503a5418]
    code: String should match pattern '^[A-Z]{4}\d{4}$'
    title: String should have at least 3 characters
    credits: Input should be less than or equal to 4
    capacity: Input should be greater than or equal to 1

python uni.py courses
-> OK 200 courses: [request 5bf7a52e7883]
  BSWE4321  Distributed Software Systems credits 2 capacity 40

python uni.py enroll 120201234 BSWE4321
-> OK 201 120201234 enrolled in BSWE4321 [request 66ff1642118a]

python uni.py enroll 120201234 BSWE4321
-> X 409 The student is already enrolled [request 9f9615085cea]

python uni.py enroll 12020 BSWE9999
-> X 422 The request is not valid [request 0a6e7ed9e68b]
    student_id: String should match pattern '^\d{9}$'

python uni.py schedule 120201234
-> OK 200 schedule of 120201234: [request d6a9f395e680]
  BSWE4321  Distributed Software Systems
```

### Trail of the First Enrollment (`request_id = "66ff1642118a"`)

```text
2026-12-01T19:38:22.109  courses    INFO  request                {'method': 'GET', 'path': '/courses/BSWE4321', 'status': 200, 'duration_ms': 1.0}
2026-12-01T19:38:22.110  enrollment INFO  called courses service {'code': 'BSWE4321', 'status': 200, 'duration_ms': 5.0}
2026-12-01T19:38:22.110  enrollment INFO  student enrolled       {'student_id': '120201234', 'code': 'BSWE4321', 'key': '160ac6d6bc0f48c488194fea8b6fdabd'}
2026-12-01T19:38:22.111  enrollment INFO  request                {'method': 'POST', 'path': '/enrollments', 'status': 201, 'duration_ms': 10.3}
2026-12-01T19:38:22.113  client     INFO  request                {'method': 'POST', 'path': '/enrollments', 'status': 201, 'attempts': 1, 'replayed': False, 'duration_ms': 60.5}
```

- **Log lines produced:** **5 log lines** across all three components (1 in `courses`, 3 in `enrollment`, 1 in `client`).
- **Why was the second enroll rejected even with a new key?**
  A fresh idempotency key indicates a new logical intent to enroll. When the server executed the request body, business logic correctly detected that student `120201234` was already recorded in that course and returned `409 Conflict`. Idempotency keys prevent accidental duplication of the *same* operation, but they do not bypass domain validation.

---

## Experiment 2 · The Lost Reply (`LOSE_FIRST_REPLY = 1`)

### Results Table

| How the client sent it | What the client printed | Was the student enrolled? | Was the client right? |
| :--- | :--- | :---: | :---: |
| No key, no retry (`--no-key`) | `? no answer: the outcome is UNKNOWN. Check before trying again. [request c13c5b6b8eca]` | Yes | Yes (accurately stated unknown rather than guessing) |
| No key, forced retry (`--no-key --force-retry`) | `X 409 The student is already enrolled [request e5fc6c174ec8]` | Yes | No (confusing error message shown to user even though initial intent succeeded) |
| With a key (default) | `OK 201 120200003 enrolled in BSWE4321 (answer replayed: it was already done) [request 442f3c160b65]` | Yes | Yes (transparently recovered the lost reply) |

### Trail of the Third Operation (`request_id = "442f3c160b65"`)

```text
2026-12-01T19:48:26.492  courses    INFO    request                {'method': 'GET', 'path': '/courses/BSWE4321', 'status': 200, 'duration_ms': 0.8}
2026-12-01T19:48:26.493  enrollment INFO    called courses service {'code': 'BSWE4321', 'status': 200, 'duration_ms': 15.4}
2026-12-01T19:48:26.493  enrollment INFO    student enrolled       {'student_id': '120200003', 'code': 'BSWE4321', 'key': '866d92f5ce5e47b881dec430144bbf19'}
2026-12-01T19:48:28.483  client     WARNING attempt failed         {'attempt': 1, 'reason': 'timeout'}
2026-12-01T19:48:28.995  enrollment INFO    idempotent replay      {'key': '866d92f5ce5e47b881dec430144bbf19'}
2026-12-01T19:48:28.997  enrollment INFO    request                {'method': 'POST', 'path': '/enrollments', 'status': 201, 'duration_ms': 3.2}
2026-12-01T19:48:28.998  client     INFO    request                {'method': 'POST', 'path': '/enrollments', 'status': 201, 'attempts': 2, 'replayed': True, 'duration_ms': 2573.5}
2026-12-01T19:48:29.503  enrollment INFO    request                {'method': 'POST', 'path': '/enrollments', 'status': 201, 'duration_ms': 3026.2}
```

- **Explanation:** On attempt 1, the Enrollment Service enrolled the student and held the response for 3s (`LOSE_FIRST_REPLY`). The client timed out at 2.0s, logged a warning, and backed off for 0.5s. On attempt 2 (`19:48:28.995`), the client resent the request with the identical `Idempotency-Key`. The Enrollment Service recognized the key, skipped repeating course checks, attached `Idempotent-Replayed: true`, and immediately returned the saved `201` response in 3.2 ms.
- **Example where forced retry without a key does real harm:** In a banking service (`POST /transfers`), if debiting money succeeds on the server but the confirmation is lost, forcing an unkeyed retry transfers money a second time and debits the account twice.

---

## Experiment 3 · Time Seen by the Client and by the Services (`COURSES_DELAY = 0.3`)

### Summary Table

| Seen by | Request | p50 (ms) | p95 (ms) |
| :--- | :--- | :---: | :---: |
| `client` | `POST /enrollments` | 342.7 | 374.1 |
| `enrollment` | `POST /enrollments` | 317.7 | 345.5 |
| `courses` | `GET /courses/{id}` | 313.1 | 320.7 |

- **Difference between rows:** `courses` measures its internal execution plus sleep (`~313 ms`). `enrollment` measures the full duration of its handler including the outbound HTTP call to `courses` (`317.7 ms`, adding `~4.6 ms` for local HTTP IPC and validation). `client` measures the total round trip from process socket open to response completion (`342.7 ms`, adding network round-trip, client parsing, and command dispatch overhead).
- **Which number matters to the student?** The **client** number (`342.7 ms`), because user perception encompasses the total end-to-end elapsed latency. Engineering teams must measure at the client to detect client-side bottlenecks, connection timeouts, and network transfer overhead invisible to server-side telemetry.

---

## Experiment 4 · A Batch That Is Safe to Run Twice

- **Step 3 (run, interrupt at item 20 with `Ctrl+C`, run again):**
  ```text
  {'ok': 19, 'replayed': 21, 'rejected': 0, 'unknown': 0} in 7.1 s
  ```
- **Step 4 (run a third time with `--no-key`):**
  ```text
  {'ok': 0, 'replayed': 0, 'rejected': 40, 'unknown': 0} in 13.8 s
  ```
- **Why does a second run send the same keys? What would happen if it used `uuid4()`?**
  In `cmd_enroll_batch`, keys are generated deterministically using `hashlib.sha256(f"{args.file}:{line}".encode()).hexdigest()[:32]`. Since the file path and line content are identical on repeated runs, identical keys are generated. If it used random `uuid4()`, every re-run would generate new keys, causing all previously completed entries to be rejected with `409` conflict instead of cleanly replayed.
- **What happened to the request in progress during `Ctrl+C`?**
  When interrupted around line 20, line 21 had already completed on the server before the local socket terminated. When re-run, line 21 sent its deterministic key, the server saw it in `saved_replies`, and counted it as `replayed: 21` (lines 1–21 replayed, lines 22–40 newly enrolled).

---

## Challenge · Make the Keys Robust

1. **Keys Expire (`IDEMPOTENCY_TTL = 5` s):**
   - Attempt 1: `OK 201 120208888 enrolled in BSWE4321 [request d2ca1f2fa235]`
   - Attempt 2 (< 5s): `OK 201 120208888 enrolled in BSWE4321 (answer replayed: it was already done) [request c12913729636]`
   - Attempt 3 (> 5s): `X 409 The student is already enrolled [request 59bcd840e1e9]`
   - *Implication:* A client may only retry safely within the configured TTL window. Once expired, the cache is evicted, and retries are treated as fresh requests.
2. **Concurrent in-flight requests with identical key (`in_progress` lock):**
   - Running two commands simultaneously with `--key test-key-01` resulted in:
     - Worker 1: `X 409 A request with this Idempotency-Key is still in progress [request 2cad4dfeaa94]`
     - Worker 2: `OK 201 120207777 enrolled in BSWE4321 [request f40138555407]`
3. **Parallel batch execution (`--workers 1` vs. `--workers 8`):**
   - `--workers 1`: `{'ok': 40, 'replayed': 0, 'rejected': 0, 'unknown': 0} in 16.3 s`
   - `--workers 8`: `{'ok': 9, 'replayed': 31, 'rejected': 0, 'unknown': 0} in 0.7 s`
   - Re-running `--workers 8`: `{'ok': 0, 'replayed': 40, 'rejected': 0, 'unknown': 0} in 0.2 s`
   - *Is the batch still safe to run twice?* Yes, because each line has its own independent deterministic key, and server state mutations are protected by locking.