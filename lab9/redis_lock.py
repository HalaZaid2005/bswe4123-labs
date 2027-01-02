"""Lab 8 - a simple distributed lock in Redis (Lecture 8).

    with RedisLock(r, "seat:BSWE4321", ttl_ms=5000):
        ...  # only one process, on any machine, runs this block at a time
"""
import time
import uuid

import redis

# Delete the key ONLY if it still holds our token, in one step inside Redis.
RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


class LockNotAcquired(Exception):
    """Another process held the lock for the whole waiting time."""


class RedisLock:
    def __init__(self, r: redis.Redis, name: str, ttl_ms: int = 5000, wait_s: float = 10.0):
        self.r = r
        self.key = f"lock:{name}"
        self.ttl_ms = ttl_ms        # the lease: the lock frees itself after this time
        self.wait_s = wait_s        # how long to keep trying before giving up
        self.token = uuid.uuid4().hex  # proves that the lock is ours when we release it
        self.released_in_time = None

    def acquire(self) -> None:
        deadline = time.monotonic() + self.wait_s
        while True:
            # NX: only if the key does not exist. PX: expire after ttl_ms milliseconds.
            if self.r.set(self.key, self.token, nx=True, px=self.ttl_ms):
                return
            if time.monotonic() > deadline:
                raise LockNotAcquired(self.key)
            time.sleep(0.02)

    def release(self) -> bool:
        """True if we still held the lock; False if it had expired (and maybe someone else has it)."""
        self.released_in_time = self.r.eval(RELEASE, 1, self.key, self.token) == 1
        return self.released_in_time

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False