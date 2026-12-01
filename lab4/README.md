# Lab 4: Validation, Error Handling and Logging

- **Name:** Hala Zuhair Zaid

---

## Part A · Read the Code Questions (`observability.py`)

1. **Why does the middleware reuse the `X-Request-ID` it receives instead of always making a new id?**
   So that a single request keeps the exact same correlation id as it travels from the client to Enrollment Service and then to Courses Service. That lets us search one id and find every log line belonging to that request across all services.
2. **Why is the request id kept in a `ContextVar` and not in a normal global variable?**
   If 50 concurrent requests shared one global variable, each arriving request would overwrite the variable and mix up the `request_id`s of other requests. A `ContextVar` isolates the value per async task / request context.
3. **For an unexpected crash, the client receives only `"Internal server error"`, while the log keeps the details. Why?**
   Exposing stack traces or internal exception details to clients is a security risk and unhelpful to callers. Keeping the full exception in the server log lets engineers debug the cause using the `request_id`, while the client gets a clean, uniform `500` error.
4. **What do a `404`, a `409` and a `422` answer have in common now?**
   Every error response from both services now uses the exact same JSON envelope: `{"error": {"status", "message", "request_id"}}` (with `"details"` added for `422`), and returns the `X-Request-ID` response header.

---

## Experiment 1 · Validation and One Error Format (`check_errors.py`)

### Results Table

| Case | Status | Message (or field and problem) | Client's fault? |
| :--- | :---: | :--- | :--- |
| create a valid course | `200` | Course `BSWE4321` saved (`capacity: 1`) | No |
| lower-case course code | `422` | `code`: String should match pattern `'^[A-Z]{4}\d{4}$'` | Yes |
| three problems at once | `422` | `title`: cannot be only spaces; `credits`: `<= 4`; `capacity`: Field required | Yes |
| course that does not exist | `404` | `Course BSWE9999 not found` | Yes |
| route that does not exist | `404` | `Not Found` | Yes |
| student id too short | `422` | `student_id`: String should match pattern `'^\d{9}$'` | Yes |
| valid enrollment | `201` | Student `120201234` enrolled in `BSWE4321` | No |
| course is now full | `409` | `The course is full` | No (state forbids it) |

### Record and Answer

- **How many problems did the service report for "three problems at once"? Why is it better to report all of them in one answer?**
  It reported **3 problems** (`title`, `credits`, and `capacity`). Returning all validation errors together allows the client to fix every bad field in a single round trip rather than discovering one error per request.
- **In `/docs` (`Course` schema), where do the rules appear and who benefits?**
  They appear directly inside the OpenAPI schema definition (`pattern`, `minLength`, `maxLength`, `minimum`, `maximum`). Client developers and API users benefit because they can inspect the exact input contract before calling the API.
- **Fields on one `422` log line in Courses Service:**
  The warning line has `time`, `level`, `service`, `request_id`, `message` (`"invalid request"`), and `problems`; the request summary line has `time`, `level`, `service`, `request_id`, `message` (`"request"`), `method`, `path`, `status` (`422`), and `duration_ms`.

---

## Experiment 2 · Follow One Request Across Two Services (`trace_one.py`)

### Log Lines for `request_id = "lab4-hala-1"` (in time order)

```text
2026-12-01T17:53:28.281  courses     INFO  request                  {"method": "GET", "path": "/courses/BSWE4321", "status": 200, "duration_ms": 1.4}
2026-12-01T17:53:28.282  enrollment  INFO  called courses service   {"code": "BSWE4321", "status": 200, "duration_ms": 4.6}
2026-12-01T17:53:28.282  enrollment  INFO  course full              {"code": "BSWE4321", "capacity": 1}
2026-12-01T17:53:28.283  enrollment  INFO  request                  {"method": "POST", "path": "/enrollments", "status": 409, "duration_ms": 6.3}
```

### Request Path

```text
client --(POST /enrollments)--> Enrollment --(GET /courses/BSWE4321)--> Courses (200, 1.4 ms)
       <--(409, 6.3 ms)------- Enrollment <--(200, 4.6 ms round-trip)-- Courses
```

- **Comparing `duration_ms` (`6.3 ms` in Enrollment vs. `1.4 ms` in Courses):**
  Courses took `1.4 ms` locally, while the HTTP round trip from Enrollment to Courses took `4.6 ms` (so `3.2 ms` went to HTTP/TCP communication and JSON serialization/parsing). The remaining `6.3 - 4.6 = 1.7 ms` in Enrollment was spent on Pydantic validation, checking capacity, logging, and building the `409` response.
- **Without `request_id`, how could you match lines if 200 students enrolled in the same second?**
  You could not reliably match them by timestamp alone, because hundreds of log lines from different requests would share the exact same second and interleave across both services.

---

## Experiment 3 · Logs as Data: `p50` and `p95` (`COURSES_DELAY = 0.2`)

### Output (`load_test.py` + `analyze_logs.py`)

```text
status codes: {201: 78, 404: 22}
410 log lines, 205 requests

Requests by service and status:
  courses     200  83
  courses     404  22
  enrollment  201  78
  enrollment  404  22

Response time by service and path (ms):
  service     request                            count      p50      p95
  courses     GET /courses/{id}                    100    209.0    218.5
  courses     PUT /courses/{id}                      5    214.6    218.1
  enrollment  POST /enrollments                    100    216.8    231.1
```

### Summary Table

| Service and request | Count | p50 (ms) | p95 (ms) |
| :--- | :---: | :---: | :---: |
| `courses · GET /courses/{id}` | 100 | 209.0 | 218.5 |
| `enrollment · POST /enrollments` | 100 | 216.8 | 231.1 |

### Record and Answer

- **What do `p50` and `p95` mean, and why look at `p95` instead of only the average?**
  `p50` is the median (50% of requests finished at or below this time), and `p95` is the 95th percentile (95% of requests finished at or below this time, capturing the slowest 5% tail). Averages can hide slow outliers or be skewed by a single spike, whereas `p95` shows the worst experience most real users still see.
- **Why is `POST /enrollments` always slightly larger than `GET /courses/{id}`?**
  Because every `POST /enrollments` must call `GET /courses/{id}` and wait for its response (`209.0 ms`), plus add HTTP client/network overhead, validation, and enrollment logic (`216.8 ms` total).
- **How many requests ended with `404`? Service problem or client problem?**
  **`22` requests** ended with `404` (because `load_test.py` randomly sent `"BSWE9999"`). This is a **client** issue (requesting a non-existent course), not a bug in the service.

---

## Experiment 4 · Diagnose a Failure from the Logs (`COURSES_FAIL_RATE = 0.2`)

### Failed Request Trace (`request_id = "b4c09fe76bf7"`)

```text
2026-12-01T18:04:31.069  courses     ERROR   unhandled error              {'error': 'RuntimeError: simulated bug in the Courses Service'}
2026-12-01T18:04:31.069  courses     INFO    request                      {'method': 'GET', 'path': '/courses/BSWE3311', 'status': 500, 'duration_ms': 0.7}
2026-12-01T18:04:31.071  enrollment  INFO    called courses service       {'code': 'BSWE3311', 'status': 500, 'duration_ms': 21.8}
2026-12-01T18:04:31.073  enrollment  ERROR   unhandled error              {'error': "HTTPStatusError: Server error '500 Internal Server Error' for url 'http://127.0.0.1:8001/courses/BSWE3311'"}
2026-12-01T18:04:31.073  enrollment  INFO    request                      {'method': 'POST', 'path': '/enrollments', 'status': 500, 'duration_ms': 26.0}
```

- **Where did the failure start, and what did Enrollment answer its client?**
  The failure started inside the **Courses Service** (`RuntimeError: simulated bug in the Courses Service`), which returned `500`. Enrollment Service called `reply.raise_for_status()`, crashed with `HTTPStatusError`, and answered its client with **`500 Internal server error`**.
- **Is that answer honest? Which status code describes it better, and why does it matter for retries?**
  No, `500` is misleading because it implies an internal bug in Enrollment itself. **`502 Bad Gateway`** is the honest status code: it tells the client that the upstream dependency returned an invalid/error response (and if the operation is idempotent, retrying may succeed).

---

## Challenge · A Clearer Enrollment Service

1. **Upstream `5xx` now returns `502` (Repeated Experiment 4 output):**
   ```text
   enrollment  201  55
   enrollment  404  24
   enrollment  502  21

   Warnings and errors:
     22  unhandled error               (only inside courses service)
     21  courses service returned error (logged cleanly by enrollment service)
   ```
   Failed upstream calls now end cleanly with **`502`** (`"The Courses Service failed to answer correctly"`) and no `"unhandled error"` appears in `enrollment`.

2. **Slow call warning (`SLOW_MS = 500`, tested with `COURSES_DELAY = 0.8`):**
   ```text
   2026-12-01T18:14:52.011  courses     INFO     course not found              {'code': 'BSWE4321'}
   2026-12-01T18:14:52.012  courses     INFO     request                       {'method': 'GET', 'path': '/courses/BSWE4321', 'status': 404, 'duration_ms': 815.9}
   2026-12-01T18:14:52.013  enrollment  INFO     called courses service        {'code': 'BSWE4321', 'status': 404, 'duration_ms': 829.3}
   2026-12-01T18:14:52.013  enrollment  WARNING  slow call to courses service  {'code': 'BSWE4321', 'duration_ms': 829.3, 'slow_ms': 500.0}
   2026-12-01T18:14:52.014  enrollment  INFO     request                       {'method': 'POST', 'path': '/enrollments', 'status': 404, 'duration_ms': 830.7}
   ```

3. **Bonus (`ThreadPoolExecutor` and `request_id`):**
   Without copying the context, worker threads created by `ThreadPoolExecutor` start with a fresh `ContextVar` whose default is `"-"`, so log lines emitted inside `fetch_course` show `"request_id": "-"`. Using `contextvars.copy_context().run` when submitting each task in `schedule()` copies the current request's `ContextVar` into each worker thread so all logs keep the true `request_id`.