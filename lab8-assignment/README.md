# Lab Assignment 8: No Double Booking of Exam Rooms

- **Name:** Hala Zuhair Zaid

---

## Files Included

- `compose.yaml` — Multi-container definition running Redis, RabbitMQ, 3 copies of Exam Scheduler (`ports: 8002-8004:8002`), and 3 copies of the Daily Reminder worker.
- `scheduler_service.py` — Exam Scheduler service maintaining state in Redis with configurable concurrency control (`PROTECTION_MODE`: `none`, `lock`, `atomic`).
- `redis_lock.py` — Distributed Redis lock implementation with lease TTL and atomic token-checked release via Lua.
- `reminder.py` — Daily reminder worker implementing leader election via Redis leases.
- `rush_booking.py` — Concurrency testing script sending 20 simultaneous bookings for the same room and hour across 3 scheduler replicas.

---

## Commands Used to Run Everything

**1. Launch Redis, RabbitMQ, 3 Scheduler replicas, and 3 Reminder workers:**
```powershell
docker compose up -d --scale scheduler=3 --scale reminder=3
```

**2. Test Step 1 (Unprotected Concurrency):**
Set `PROTECTION_MODE: "none"` in `compose.yaml`, update containers, and run:
```powershell
docker compose up -d --scale scheduler=3
python rush_booking.py 10
```

**3. Test Step 2 (Redis Distributed Lock):**
Set `PROTECTION_MODE: "lock"` in `compose.yaml`, update containers, and run:
```powershell
docker compose up -d --scale scheduler=3
python rush_booking.py 12
```

**4. Test Step 3 (Atomic Step via `SET ... NX`):**
Set `PROTECTION_MODE: "atomic"` in `compose.yaml`, update containers, and run:
```powershell
docker compose up -d --scale scheduler=3
python rush_booking.py 14
```

**5. Test Step 4 (Leader Election & Failover):**
```powershell
docker compose logs --tail 15 -f reminder
docker compose exec redis redis-cli get leader:reminder
docker stop <leader_container_name>
docker compose logs --tail 15 -f reminder
```

---

## Step 1 · Unprotected Concurrent Bookings (Race Condition)

### Output (`python rush_booking.py 10` with `PROTECTION_MODE = "none"`)

```text
Results for Room B205 at 10:00 on 2026-12-10:
  Status codes : {201: 20}
  Served by    : {'b599c8fb5f57': 7, 'db8dde4ca765': 7, 'a78f63e80614': 6}
  Total time   : 0.47 s
  In Redis     : 20 booking(s) saved -> Double booked: True
  Exams saved  : ['EX114', 'EX112', 'EX110', 'EX100', 'EX118', 'EX108', 'EX117', 'EX109', 'EX119', 'EX115', 'EX101', 'EX106', 'EX102', 'EX116', 'EX111', 'EX104', 'EX105', 'EX113', 'EX103', 'EX107']
```

- **Explanation:**
  When 20 concurrent requests arrived across the three replicas (`b599...`: 7, `db8d...`: 7, `a78f...`: 6), all replicas executed the check `if r.exists(slot_key)` simultaneously before any replica wrote its reservation. Because the slot was vacant during the check, all 20 requests proceeded to commit, resulting in **20 duplicate bookings** for the same room and hour (`Double booked: True`).

---

## Step 2 · Protecting with a Redis Distributed Lock

### Output (`python rush_booking.py 12` with `PROTECTION_MODE = "lock"`)

```text
Results for Room B205 at 12:00 on 2026-12-10:
  Status codes : {409: 19, 201: 1}
  Served by    : {'c7d5c4b33ebe': 7, 'e28d9abb52f0': 7, 'd7ce2a810ace': 6}
  Total time   : 0.63 s
  In Redis     : 1 booking(s) saved -> Double booked: False
  Exams saved  : ['EX116']
```

- **Explanation & Time:**
  - **Result:** Exactly **1 booking succeeded** (`EX116` received `201`), and **19 bookings were rejected with `409 Conflict`**. In Redis: `Double booked: False`.
  - **Execution Time:** **`0.63 s`**.
  - **Mechanism:** `RedisLock(r, "room:B205:2026-12-10:12")` uses `SET lock:name token NX PX 5000`. Only one replica enters the critical section to check availability and write the reservation. Subsequent requests acquiring the lock discover that the slot is already occupied and return `409`. The lock is safely released via an atomic Lua script that compares the caller's UUID token.

---

## Step 3 · Atomic Reservation (`SET ... NX`) vs. Distributed Lock

### Output (`python rush_booking.py 14` with `PROTECTION_MODE = "atomic"`)

```text
Results for Room B205 at 14:00 on 2026-12-10:
  Status codes : {409: 19, 201: 1}
  Served by    : {'5875854d4ec5': 7, '9585133dddf3': 7, '70777d3d3039': 6}
  Total time   : 0.47 s
  In Redis     : 1 booking(s) saved -> Double booked: False
  Exams saved  : ['EX111']
```

### Comparison and Decision

| Metric | Redis Distributed Lock (Step 2) | Atomic `SET ... NX` (Step 3) |
| :--- | :---: | :---: |
| **Status Codes** | `{201: 1, 409: 19}` | `{201: 1, 409: 19}` |
| **Total Run Time** | `0.63 s` | **`0.47 s`** |
| **Round Trips to Redis** | Multiple (`acquire`, `check`, `write`, `release`) | **Single atomic command** (`SET nx=True`) |
| **Edge-case Risks** | Deadlock risk if lease fails; lock expiry mid-task | No lease expiration bugs; no deadlock |

- **Which solution to keep and why:**
  I would keep the **Atomic (`SET ... NX`) approach**. Because room reservation is a discrete slot allocation, setting the key atomically with `NX=True` provides absolute mutual exclusion in a single round-trip without acquiring, renewing, or releasing locks. It eliminates lease-timeout race conditions and provides faster response times (`0.47 s` vs. `0.63 s`).

---

## Step 4 · Leader Election for the Reminder Job

### Log Lines of Leader Failover

```text
reminder-1  | [ddadb48825b3] round 348: daily reminder sent to students
reminder-1  | [ddadb48825b3] round 349: daily reminder sent to students
reminder-3  | [03a11a8d76bd] waiting (current leader is ddadb48825b3)
reminder-2  | [786ee8d727a5] waiting (current leader is ddadb48825b3)
# [Executed: docker stop lab8-assignment-reminder-1]
reminder-3  | [03a11a8d76bd] waiting (current leader is ddadb48825b3)
reminder-2  | [786ee8d727a5] waiting (current leader is ddadb48825b3)
reminder-3  | [03a11a8d76bd] I am the leader now (sending exam reminders)
reminder-3  | [03a11a8d76bd] round 1: daily reminder sent to students
reminder-2  | [786ee8d727a5] waiting (current leader is 03a11a8d76bd)
reminder-3  | [03a11a8d76bd] round 2: daily reminder sent to students
```

- **How long did failover take?**
  It took approximately **`6.0 seconds`** (matching `LEASE_MS = 6000 ms`). The remaining replicas waited for the key `leader:reminder` to expire before competing to claim the lease with `SET ... NX PX 6000`.
- **What a Fencing Token would protect against here:**
  If the active leader experiences a temporary pause (such as a 10-second GC pause or OS thread freeze), its 6-second lease expires in Redis and a new leader is elected. When the old leader unpauses, it might send out reminders before discovering it lost leadership, resulting in duplicate emails. A **fencing token** (a monotonically increasing number obtained via `INCR leader:epoch`) attached to every action ensures external receivers or storage reject any request bearing a token lower than the latest accepted epoch.