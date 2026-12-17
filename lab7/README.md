# Lab 7: Packaging Services with Docker Compose

- **Name:** Hala Zuhair Zaid

---

## Part A & B · Read the Code Questions

1. **Inside the enrollment container, why is `COURSES_URL` set to `http://courses:8001` and not `http://localhost:8001`?**
   Inside a Docker container, `localhost` (127.0.0.1) refers to the loopback interface of *that container only*, not the host machine or other containers. In a Docker Compose network, containers resolve each other via service names (`courses:8001`) resolved by Docker's embedded DNS server.
2. **What does `condition: service_healthy` make Compose wait for? How does Docker decide that RabbitMQ is healthy?**
   It makes Compose wait to start dependent containers until the target service's healthcheck command exits with code 0. For RabbitMQ, Docker periodically executes `rabbitmq-diagnostics -q ping`; once RabbitMQ answers that probe successfully, Docker marks it `healthy`.
3. **The ready check of the Enrollment Service calls the Courses Service, but its live check does not. Why must they be different?**
   - `/health/live` only asks: *Is this service process alive?* If it fails, Docker restarts the container.
   - `/health/ready` asks: *Can this service accept real user requests right now?* Enrollment strictly requires Courses to function; if Courses is down, Enrollment is not ready, but it should not be continually restarted by Docker as long as its own process is alive.
4. **Only enrollment and courses publish a port, and notifier none. Why does the notifier not need one?**
   `notifier` is an event consumer/worker that pulls tasks outbound from RabbitMQ. It does not run an HTTP server and never receives inbound HTTP requests from users or other services, so it has no listening port to publish to the host.

---

## Experiment 1 · The Whole System with One Command

### Build & Status

- **First build time:** ~`717.8 s` (fetching base image and compiling dependencies without layer cache).
- **Image size (`docker images lab7-courses`):** **`220 MB`** (`CONTENT SIZE: 53.4 MB`).
- **Initial container statuses (`docker compose ps`):**
  - `lab7-courses-1`: `Up (healthy)`, port `8001->8001`
  - `lab7-enrollment-1`: `Up (healthy)`, port `8002->8002`
  - `lab7-rabbitmq-1`: `Up (healthy)`, port `15672->15672`
  - `lab7-notifier-1`: `Up`

### Notifier Worker Output

```text
17:48:09 [9fa81fe5a43c] waiting for messages on 'notifications' (Ctrl+C to stop)
17:57:08 [9fa81fe5a43c] sent d0659510 to 120201234 (BSWE4321)
```

- **Line in `outbox.log`:**
  `17:57:08 9fa81fe5a43c d0659510559e4d2c9c987dede5379b38 to 120201234: enrolled in BSWE4321`
- **Worker name:** **`9fa81fe5a43c`**. It matches the short container ID of `lab7-notifier-1`, provided via `socket.gethostname()`.

---

## Experiment 2 · Names and Networks

### DNS Resolution Output (`resolve.py` inside `enrollment`)

```text
courses      -> 172.19.0.2
rabbitmq     -> 172.19.0.3
notifier     -> 172.19.0.4
localhost    -> 127.0.0.1
```

- **Meaning of `localhost` inside the enrollment container:**
  It refers exclusively to container `lab7-enrollment-1` itself (`127.0.0.1`), not the host PC.
- **Who answers these name lookups?**
  Docker's internal embedded DNS server (operating at `127.0.0.11` within the user-defined bridge network `lab7_default`).
- **Browser accessing `http://courses:8001/courses` vs `http://localhost:8001/courses`:**
  `http://courses:8001/courses` fails on the host because the host operating system's DNS resolver knows nothing about Docker Compose container service names. `http://localhost:8001/courses` succeeds because the Compose file mapped host port `8001` to container port `8001` (`8001:8001`).

---

## Experiment 3 · Startup Order and Failures

### Stopping `courses` (`docker compose stop courses`)

1. After ~15 seconds (3 failed healthcheck intervals), `lab7-enrollment-1` changed from `healthy` to **`unhealthy`** because its `/health/ready` check failed to reach Courses.
2. `python uni.py enroll 120209999 BSWE4321` returned:
   `? no answer: the outcome is UNKNOWN. Check before trying again. [request 36cda76a0f46]`
3. Upon `docker compose start courses`, Courses became healthy and Enrollment automatically transitioned back to **`healthy`**.
4. *Why relying on uncoordinated restarts is poor design:* Starting consumers without health checks causes repeated process crashes and logs filled with transient connection exceptions (`AMQPConnectionError`), consuming unnecessary CPU cycles and risking backoff storms.

---

## Experiment 4 · Several Copies of a Service

### 1. Three Notifier Workers (`--scale notifier=3`)

9 enrollments were sent via `1..9 | % { python uni.py enroll "12020000$_" BSWE4321 }`:
- `notifier-1` (`9fa81fe5a43c`): handled 3 emails (`d2c54dd0`, `933e6476`, `5a8cd45c`)
- `notifier-2` (`3305dc39bcc8`): handled 3 emails (`7118c62b`, `66afba66`, `bda8620f`)
- `notifier-3` (`ed2c650bf87b`): handled 3 emails (`6ffe1c48`, `c85efc55`, `28873d84`)
- **Distribution:** Exactly 3 emails per worker. Every worker participated because RabbitMQ round-robin dispatches messages to all active competing consumers with `prefetch_count=1`.

### 2. Three Copies of Courses (`--scale courses=3`)

```text
courses -> 172.19.0.2, 172.19.0.3, 172.19.0.6

PUT BSWE4321: 200
PUT BSWE4123: 200
PUT BSWE3311: 200
PUT BSWE3420: 200
PUT BSWE2210: 200

Asking for each course 3 times:
GET BSWE4321: [404, 404, 404]
GET BSWE4123: [404, 404, 404]
GET BSWE3311: [404, 200, 404]
GET BSWE3420: [404, 200, 200]
GET BSWE2210: [404, 404, 404]

Who answered:
  {'status': 'ready', 'container': '2d1d134b082f', 'courses': 1}
  {'status': 'ready', 'container': '2d1d134b082f', 'courses': 1}
  {'status': 'ready', 'container': 'c39e5b148888', 'courses': 0}
  {'status': 'ready', 'container': '2d1d134b082f', 'courses': 1}
  {'status': 'ready', 'container': 'c39e5b148888', 'courses': 0}
  {'status': 'ready', 'container': 'c39e5b148888', 'courses': 0}
```

- **Explanation:** Each container maintains its own separate in-memory dictionary `courses: dict[str, Course] = {}`. A `PUT` request was routed by Docker DNS round-robin to container `2d1d134b082f`, saving the course only in that container's RAM. Subsequent `GET` requests routed to the other two replicas (`c39e5b148888` having `courses: 0`) returned `404 Not Found`.
- **What must change before running multiple copies:** The service must become truly **stateless** by moving application state out of local memory into an external, shared data tier (such as a database or Redis cache).

---

## Challenge Improvements

1. **Multi-layer Caching & Non-Root User (`Dockerfile`):**
   Dependencies are installed from `requirements.txt` before application code is copied. Modifying a `.py` file now rebuilds in **under 2 seconds** (reusing cached library layers) and runs as non-root `appuser (uid 1000)`.
2. **Settings in `.env`:**
   Centralized `COURSES_URL`, `RABBIT_URL`, and `PYTHONUNBUFFERED` into a single `.env` file loaded via `env_file: .env`.
3. **Resilient Worker:**
   `notifier.py` connects with exponential backoff (`1s, 2s, 4s, 8s... max 30s`) upon startup instead of crashing when RabbitMQ is temporarily unreachable.