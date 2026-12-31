# Lab 8: The Last Seat: Distributed Locks and Leader Election

- **Name:** Hala Zuhair Zaid

---

## Part A · Read the Code Questions

1. **In `take_seat()`, what can another request do between line "1. check" and line "2. save"? Why does `WORK_DELAY` make this easier to see?**
   Another concurrent request can read the exact same seat count before the first request finishes saving its enrollment. Because both see free seats remaining, both proceed to save their enrollments, causing an **overbooking race condition**. Artificial delay (`WORK_DELAY = 0.2s`) widens this vulnerable critical-section window, allowing multiple concurrent requests to slip between the check and the save.
2. **What do `nx=True` and `px=...` do in `acquire()`? What would happen without `px` if a copy crashed while holding the lock?**
   - `nx=True` (Set if Not eXists) guarantees mutual exclusion: only one process creates the key.
   - `px=ttl_ms` sets an automatic millisecond expiration on the key (a lease).
   - Without `px`, if a worker crashes, is killed, or hangs while holding the lock, the lock key would remain in Redis forever (**deadlock**), and no other process could ever register for that course.
3. **Why does `release()` use a small Lua script instead of a plain `r.delete(self.key)`?**
   If the lock holder's work took longer than the lease TTL, its lock expired and another process acquired it. A plain `r.delete(self.key)` would unsafely delete the *other* process's lock! The Lua script runs atomically inside Redis: it inspects `if redis.call('get', KEYS[1]) == ARGV[1]` (comparing our unique UUID token) and only deletes the key if it still belongs to us.
4. **Why is `ports: "8002-8004:8002"` needed when the service has three copies?**
   Multiple containers running on the same host cannot bind to the exact same host port. By specifying the port range `"8002-8004:8002"`, Docker Compose maps replica 1 to host port 8002, replica 2 to 8003, and replica 3 to 8004, allowing all three replicas to be targeted concurrently from the host during rush tests.

---

## Experiment 1 · Three Copies, One Seat Check, No Lock

### Output (`python rush.py RUSH0001 5 30` with `USE_LOCK: "0"`)

```text
answers:   {201: 30}
served by: {'8ed1ebbeecc6': 10, 'c815639ed3cf': 10, 'c3026a880375': 10}
slowest:   0.38 s   whole rush: 0.39 s
in Redis:  30 students for 5 seats  -> overbooked by 25
```

- **Analysis:**
  All 30 students received `201 Created` for a course that had only **5 available seats**, resulting in an overbooking of **25 extra students**.
- **Distribution:**
  The 30 requests were evenly balanced across the three replicas (10 requests handled by each container).
- **Two students step-by-step race:**
  1. Student 1 arrives at replica 1; replica 1 queries Redis `scard course:students` and gets `0 < 5` (seat is free).
  2. While replica 1 is waiting during `WORK_DELAY`, Student 2 arrives at replica 2; replica 2 queries Redis and still sees `0 < 5` (free).
  3. Replica 1 finishes its delay and saves Student 1 to Redis.
  4. Replica 2 finishes its delay and saves Student 2 to Redis.
  Both decided a seat was available based on stale state.
- **With `WORK_DELAY = "0"` (`RUSH0004`):**
  The course was still overbooked. Even without artificial delay, network scheduling and concurrent execution allow simultaneous reads before writes commit. Removing delay lowers the probability, but does not fix the race condition.

---

## Experiment 2 · The Same Rush with a Lock (`USE_LOCK: "1"`)

### Output (`python rush.py RUSH0006 5 30`)

```text
answers:   {409: 25, 201: 5}
served by: {'7103cd9e2141': 10, '36fae22cfc5f': 10, '1376019c5d4a': 10}
slowest:   6.45 s   whole rush: 6.47 s
in Redis:  5 students for 5 seats  -> overbooked by 0
```

- **Analysis:**
  Exactly **5 students** received `201 Created` and **25 students** were rejected with `409 Conflict`. There was **0 overbooking**.
- **Elapsed time difference:**
  Whole rush increased from `0.39 s` to **`6.47 s`**. Because the lock serializes the critical section, 30 requests ran sequentially through the `0.2 s` work delay (`30 × 0.2 s ≈ 6.0 s`).
- **Lock key observed in Redis:**
  `1) "lock:seat:RUSH0007"`
  - *Per-course lock granularity:* The key name includes the specific course code (`seat:{code}`). Students registering for different courses do not block each other, preserving parallelism across different courses while strictly protecting each individual course.

---

## Experiment 3 · When the Lease Is Shorter than the Work

### Output (`LOCK_TTL_MS: "2000"`, `WORK_DELAY: "3"`, `RUSH0003 3 10`)

```text
answers:   {503: 5, 409: 1, 201: 4}
served by: {'6715adbfbfe6': 4, 'c05bcc2d8828': 3, '4e39960cf66a': 3}
slowest:   11.15 s   whole rush: 11.17 s
in Redis:  4 students for 3 seats  -> overbooked by 1
```

- **Warning logged in `enrollment`:**
  ```text
  {"time": "2026-12-31T19:44:57.298", "level": "WARNING", "service": "enrollment", "message": "lock expired before release", "key": "lock:seat:RUSH0003", "ttl_ms": 2000}
  ```
- **Timeline explanation of the bug:**
  - `t = 0.0 s`: Request 1 acquires lock (lease expires at `t = 2.0 s`) and enters critical section (`WORK_DELAY = 3 s`).
  - `t = 2.0 s`: Request 1 is still working. The lease expires in Redis.
  - `t = 2.02 s`: Request 2 acquires the now-free lock key and enters the critical section while Request 1 is still in it!
  - `t = 3.0 s`: Request 1 saves its student and tries to release the lock; its release returns False because Request 2 holds the token.
  - `t = 5.0 s`: Request 2 saves its student, resulting in **`overbooked by 1`** (4 students enrolled for 3 seats).
- **Why did students receive `503`?**
  In `RedisLock.acquire()`, requests give up after waiting `wait_s = 10.0 s`. Because each request held the lock for over 3 seconds, queued requests exceeded the 10-second timeout deadline and raised `LockNotAcquired` (`503 Service Unavailable`).

---

## Experiment 4 · One Leader Among Three Schedulers

### 1. Three Schedulers Running Concurrently

```text
scheduler-1  | [4dfd3e5479b9] I am the leader now
scheduler-1  | [4dfd3e5479b9] round 1: reminder sent to all students
scheduler-1  | [4dfd3e5479b9] round 2: reminder sent to all students
scheduler-2  | [5aa234ce589d] waiting (leader is 4dfd3e5479b9)
scheduler-3  | [6e737213074e] waiting (leader is 4dfd3e5479b9)
```

- Exactly **1 copy** (`scheduler-1` / `4dfd3e5479b9`) sent reminders. The other two copies periodically verified the leader lease and waited.

### 2. Leader Fails Over (`docker stop`)

Stopping the leader container (`docker stop lab8-scheduler-1`) resulted in a graceful failover:
- After **~6 seconds** (the `LEASE_MS = 6000` expiration), the lease expired in Redis.
- `lab8-scheduler-3` (`6e737213074e`) acquired the key and became the new leader, sending round 1 of reminders.
- *Trade-off of `LEASE_MS`:* A smaller lease detects crashes faster, but increases Redis renew traffic and risks accidental failover during brief GC pauses or high network latency.

### 3. Leader Freezes and Wakes Up (`docker pause` / `docker unpause`)

```text
[6e737213074e] round 476: reminder sent to all students
[6e737213074e] round 477: reminder sent to all students
[6e737213074e] round 478: reminder sent to all students
[6e737213074e] I lost the leadership
[6e737213074e] waiting (leader is 4dfd3e5479b9)
```

- When paused for 10 seconds, `6e737213074e` missed its lease renewal deadline (`6 s`). The recovered container `4dfd3e5479b9` claimed leadership.
- Upon unpausing, `6e737213074e` executed `am_i_leader()`; the atomic Lua renewal script failed because the key had changed owners, printing `I lost the leadership` and stepping down to follower status.
- *Split-brain risk:* If the leader had performed an external action (like sending an email) *before* checking lease renewal after a pause, both the old paused leader and the new leader could execute concurrently.

---

## Challenge · Safer Seats and a Safer Leader

1. **Atomic Seat Reservation (`SEAT_MODE: "atomic"` via Lua):**
   - The entire `take_seat` logic (checking membership, verifying capacity, and adding to sets) is executed in a single atomic Lua script (`LUA_ATOMIC_TAKE_SEAT`) inside Redis.
   - Running `rush.py RUSH0008 5 30` completed in **`~0.32 s`** with **0 overbooking** and **0 lock contention**. Because Redis is single-threaded, no two requests can interleave, eliminating the need for a distributed lock.
2. **Auto-Renewing Lock (`RenewingLock`):**
   A background daemon thread automatically extends the lease (`pexpire`) every `ttl / 3` while work is active, preventing premature expiration even during prolonged `WORK_DELAY`.
3. **Fencing Tokens:**
   Each leader election increments an atomic epoch counter (`INCR leader:scheduler:epoch`). The leader includes this token with write commands; storage layers reject writes containing an epoch lower than the latest recorded epoch, shielding against zombie/paused leaders.