# Lab 3: Two Services Talking over HTTP

- **Name:** Hala Zuhair Zaid

---

## Part B · Read the Code Questions

1. **Where does the service get the address of the Courses Service, and what happens if the variable is not set?**
   It reads it from the `COURSES_URL` environment variable using `os.getenv("COURSES_URL", "http://localhost:8001")`. If the environment variable is not set, it falls back to the default `"http://localhost:8001"`.
2. **Which line makes the Enrollment Service a client of another service?**
   `reply = courses_api.get(f"/courses/{code}")` inside `fetch_course` (using the `httpx.Client` created at the top: `courses_api = httpx.Client(...)`).
3. **What does `fetch_course` return to the caller when the Courses Service is down, and when it is too slow?**
   When the Courses Service is down (`httpx.ConnectError`), it raises an `HTTPException` with status **`503`** (`"The Courses Service is unavailable"`). When it is too slow (`httpx.TimeoutException`), it raises an `HTTPException` with status **`504`** (`"The Courses Service did not answer in time"`).
4. **Why is it better to create `courses_api` once, at the top, than inside every function?**
   Creating `httpx.Client` once reuses a persistent connection pool (keep-alive TCP connections) across requests instead of opening and closing a brand-new connection on every call, which reduces latency and overhead.

---

## Experiment 1 · Two Services Working Together

- **Status codes observed:**
  1. Creating courses on Courses Service (`8001`): **`201 Created`** (`CS101` with `capacity: 1`, `SE201` with `capacity: 5`).
  2. Enrolling student `11111` in `CS101`: **`201 Created`**. Enrolling student `22222` in `CS101`: **`409 Conflict`** (rejected because `CS101` had `capacity: 1` and was full).
  3. Enrolling `11111` and `22222` in `SE201`: **`201 Created`** for both.
  4. Enrolling in non-existent course `NOPE99`: **`404 Not Found`**.
  5. Reading student `11111` schedule (`GET /students/11111/schedule`): **`200 OK`**.
- **Every HTTP request that happens for one enrollment (browser to Courses Service and back):**
  1. Browser → `POST /enrollments` to Enrollment Service (`8002`).
  2. Enrollment Service (`8002`) → `GET /courses/{code}` to Courses Service (`8001`).
  3. Courses Service (`8001`) → `200 OK` (course JSON) back to Enrollment Service (`8002`).
  4. Enrollment Service (`8002`) → `201 Created` (enrollment JSON) back to Browser.

---

## Experiment 2 · Configuration and an Unavailable Service

- **What did the Enrollment Service answer in steps 3 and 4, and was it still running?**
  In both step 3 (wrong port `9999`) and step 4 (Courses Service stopped with `Ctrl+C`), the Enrollment Service answered **`503 Service Unavailable`** (`{"detail": "The Courses Service is unavailable"}`), and yes, it remained running normally.
- **Why is `503` a better answer for the client than a crash or a `500` error?**
  A crash takes the entire Enrollment Service offline, and a `500` implies an internal bug in the Enrollment Service itself. Returning `503` clearly tells the client that an external dependency is temporarily unreachable so the client can retry later, while keeping the rest of the Enrollment Service (like `/config` and `/schedule`) alive.

---

## Experiment 3 · A Slow Service, and Threads to the Rescue

### Output (`setup_and_time.py`)

- **Sequential (`One call after another`):** `schedule: status 200, 5 courses, took 2.64 s`
- **Parallel (`Parallel (threads)`):** `schedule: status 200, 5 courses, took 0.56 s`

| Version of the schedule | `COURSES_DELAY` | Time measured (s) | Time you expected (s) |
| :--- | :---: | :---: | :---: |
| One call after another | 0.5 | 2.64 | 2.50 |
| Parallel (threads) | 0.5 | 0.56 | 0.50 |

- **Explain the two times. Why did the threads help so much here?**
  In the sequential version, the 5 HTTP requests ran one after another, so the 5 delays of `0.5 s` added up (`5 × 0.5 s ≈ 2.5 s`, measured `2.64 s`). With `ThreadPoolExecutor`, all 5 network calls ran concurrently in separate threads and waited for their `0.5 s` server delays at the same time, taking roughly the duration of a single call (`0.56 s`).
- **Would threads help the same way if each call spent its time computing instead of waiting? Why?**
  No. Threads help so much here because network requests are **I/O-bound** (threads spend their time waiting on sockets, during which Python releases the Global Interpreter Lock / GIL). If the work were **CPU-bound** computation in Python, threads would compete for the GIL and CPU cores instead of running Python code truly in parallel.

---

## Experiment 4 · How Long Should a Client Wait?

- **Status code and waiting time (`COURSES_DELAY = 3`):**
  - Step 2 (`COURSES_TIMEOUT = 1`): **`504 Gateway Timeout`** after waiting ~**1 second**.
  - Step 3 (`COURSES_TIMEOUT = 5`): **`201 Created`** after waiting ~**3 seconds**.
- **Which timeout is better on registration day vs. a nightly transcript job, and why?**
  - **Registration day:** A **short timeout** (like `1 s`) is better because live students should not be kept hanging, and failing fast frees up threads and connections so the system does not collapse under load.
  - **Nightly background transcript job:** A **longer timeout** (like `5 s` or more) is better because no user is waiting interactively, and finishing the batch job successfully despite temporary slowness is more valuable than failing fast.
  - **Trade-off:** A short timeout protects responsiveness and resources but may reject slow-but-healthy responses; a long timeout succeeds more often during slowdowns but blocks threads and clients longer when a dependency is genuinely hung.

---

## Challenge · Keep the Schedule Useful When a Service Fails

Updated `GET /students/{student_id}/schedule` with `fetch_course_or_fallback` so that if fetching a course fails with `503` or `504`, that course still appears as `{"code": code, "available": false}` and the response includes `"partial": true` (or `false` when all courses succeed).

### Output When Courses Service Is Stopped (`8001` down)

```json
{"student_id":"120201234","partial":true,"courses":[{"code":"BSWE2210","available":false},{"code":"BSWE3311","available":false},{"code":"BSWE3420","available":false},{"code":"BSWE4123","available":false},{"code":"BSWE4321","available":false}]}
```