# Lab Assignment 7: The Exam System in One Command

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `Dockerfile` — Multi-layer container image definition utilizing dependency caching and running as a non-root user (`appuser`).
- `compose.yaml` — Multi-service orchestration file defining `rabbitmq`, `bookings`, `scheduler`, `notifier`, and `timetable` with health checks and dependency ordering.
- `.env` — Centralized environment variables (`BOOKING_URL`, `RABBIT_URL`, `PYTHONUNBUFFERED`).
- `bookings_service.py` & `scheduler_service.py` — Upgraded with `/health/live` and `/health/ready` endpoints.
- `notifier.py` & `timetable_service.py` — Reliable event consumers with exponential backoff connection retry.
- `exams.py`, `make_exams_batch.py`, `exams.csv`, `messaging.py`, `observability.py`, `peek_dead.py` — Supporting client scripts and modules.

---

## Commands to Run Everything

**Start the entire multi-container stack in the background:**
```powershell
docker compose up --build -d
```

**Check service health and status:**
```powershell
docker compose ps
```

**Scale the notification workers to 3 copies:**
```powershell
docker compose up -d --scale notifier=3
```

**Run the 32-exam batch test:**
```powershell
python make_exams_batch.py
python exams.py schedule-batch exams.csv
```

**Stop and clean up containers:**
```powershell
docker compose down
```

---

## Step 1 · Dockerfile Optimization & Rebuild Time

- **Image Size:** ~`220 MB` (`CONTENT SIZE: 53.4 MB`).
- **Rebuild Time after modifying a `.py` file:** **`20.4 seconds`** (measured via `Measure-Command { docker compose build scheduler }`). Because dependencies are installed in a separate preceding layer (`COPY requirements.txt .` followed by `RUN pip install`), modifying application source code bypasses package re-installation entirely and re-uses cached layers.
- **Security:** The container runs under a dedicated unprivileged user (`useradd -u 1000 appuser`), preventing container breakout exploits from obtaining root privileges on the host kernel.

---

## Step 3 · Service Disruption and Recovery

1. **Stopping the Room Booking Service (`docker compose stop bookings`):**
   - After ~15 seconds, Docker's health check probed `/health/ready` on `bookings`, causing the `scheduler` container to transition from `healthy` to **`unhealthy`**.
   - Running `python exams.py schedule EX901 ...` returned:
     `? no answer: the outcome is UNKNOWN. Check before trying again. [request 1fc67a30de62]`
2. **Recovering the Service (`docker compose start bookings`):**
   - Upon restarting `bookings`, its health check passed, and `scheduler` automatically returned to **`healthy`**.
   - `timetable.json` correctly persisted the recovered booking:
     ```json
     {
       "2026-12-25": [
         {
           "exam_id": "EX901",
           "course_code": "BSWE4321",
           "start_hour": 10,
           "end_hour": 12,
           "room_id": "B205"
         }
       ]
     }
     ```

---

## Step 4 · Scaling the Notifier & Batch Execution

- **Scaling to 3 workers (`docker compose up -d --scale notifier=3`):**
  - Running `python exams.py schedule-batch exams.csv` successfully scheduled all **32 exams** in **`2.4 s`**.
  - `docker compose logs notifier` confirmed that the workload was distributed cleanly across `lab7-assignment-notifier-1`, `lab7-assignment-notifier-2`, and `lab7-assignment-notifier-3` via RabbitMQ's round-robin work queue (`prefetch_count=1`).
- **Can the Room Booking Service run as 3 copies today?**
  **No.** As discovered in Lab 2 and Lab 7, `bookings_service.py` stores its application state (`rooms` and `bookings` dictionaries) in local process memory (RAM). If run as 3 separate replicas behind a load balancer, `PUT /bookings` would save a reservation on only one replica, causing subsequent `GET` requests hitting the other two replicas to return `404 Not Found`. To scale `bookings` to multiple copies, the application state must be migrated to a shared Data Tier (such as PostgreSQL or Redis).