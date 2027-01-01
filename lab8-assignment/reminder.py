"""Lab Assignment 8 - Daily Reminder Leader Election."""
import os
import socket
import time
import redis

r = redis.Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"), decode_responses=True)
ME = socket.gethostname()
KEY = "leader:reminder"
LEASE_MS = int(os.getenv("LEASE_MS", "6000"))
EVERY_S = float(os.getenv("EVERY_S", "2"))

RENEW = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('pexpire', KEYS[1], ARGV[2])
end
return 0
"""


def am_i_leader() -> bool:
    if r.eval(RENEW, 1, KEY, ME, LEASE_MS) == 1:
        return True
    return bool(r.set(KEY, ME, nx=True, px=LEASE_MS))


was_leader = False
round_no = 0
while True:
    try:
        leader = am_i_leader()
        if leader and not was_leader:
            print(f"[{ME}] I am the leader now (sending exam reminders)", flush=True)
        if not leader and was_leader:
            print(f"[{ME}] I lost the leadership", flush=True)
        was_leader = leader
        if leader:
            round_no += 1
            print(f"[{ME}] round {round_no}: daily reminder sent to students", flush=True)
        else:
            print(f"[{ME}] waiting (current leader is {r.get(KEY)})", flush=True)
    except Exception as err:
        print(f"[{ME}] error: {err}", flush=True)
        was_leader = False
    time.sleep(EVERY_S)