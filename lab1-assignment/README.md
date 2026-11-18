

# Lab Assignment 1: Is the Service Up, Slow or Down?

- **Name:** Hala Zuhair Zaid

---

## Step 3 · One-Minute Monitor Output and Explanation

### Monitor Output (Step 3)

```text
[21:11:03] Round 01 | 8001: UP (6 ms) | 8002: UP (28 ms) | 8003: DOWN
[21:11:07] Round 02 | 8001: UP (9 ms) | 8002: UP (6 ms) | 8003: DOWN
[21:11:10] Round 03 | 8001: UP (21 ms) | 8002: UP (18 ms) | 8003: DOWN
[21:11:14] Round 04 | 8001: UP (4 ms) | 8002: UP (13 ms) | 8003: DOWN
[21:11:17] Round 05 | 8001: UP (5 ms) | 8002: UP (5 ms) | 8003: DOWN
[21:11:21] Round 06 | 8001: UP (5 ms) | 8002: UP (4 ms) | 8003: DOWN
[21:11:24] Round 07 | 8001: UP (5 ms) | 8002: DOWN | 8003: DOWN
[21:11:29] Round 08 | 8001: UP (29 ms) | 8002: DOWN | 8003: DOWN
[21:11:34] Round 09 | 8001: UP (5 ms) | 8002: DOWN | 8003: DOWN
[21:11:39] Round 10 | 8001: UP (4 ms) | 8002: DOWN | 8003: DOWN
[21:11:45] Round 11 | 8001: UP (20 ms) | 8002: DOWN | 8003: DOWN
[21:11:50] Round 12 | 8001: UP (5 ms) | 8002: DOWN | 8003: DOWN
[21:11:55] Round 13 | 8001: UP (5 ms) | 8002: UP (41 ms) | 8003: DOWN
[21:12:00] Round 14 | 8001: UP (8 ms) | 8002: UP (12 ms) | 8003: DOWN
[21:12:02] Round 15 | 8001: UP (16 ms) | 8002: UP (10 ms) | 8003: DOWN
[21:12:05] Round 16 | 8001: UP (21 ms) | 8002: UP (7 ms) | 8003: DOWN
[21:12:09] Round 17 | 8001: UP (16 ms) | 8002: UP (6 ms) | 8003: DOWN
[21:12:12] Round 18 | 8001: UP (7 ms) | 8002: UP (7 ms) | 8003: DOWN
[21:12:16] Round 19 | 8001: UP (9 ms) | 8002: UP (6 ms) | 8003: DOWN
[21:12:19] Round 20 | 8001: UP (6 ms) | 8002: UP (19 ms) | 8003: DOWN
[21:12:23] Round 21 | 8001: UP (28 ms) | 8002: UP (16 ms) | 8003: DOWN
[21:12:27] Round 22 | 8001: UP (29 ms) | 8002: UP (24 ms) | 8003: DOWN
[21:12:30] Round 23 | 8001: UP (8 ms) | 8002: UP (9 ms) | 8003: DOWN
[21:12:34] Round 24 | 8001: UP (4 ms) | 8002: UP (16 ms) | 8003: DOWN
[21:12:37] Round 25 | 8001: UP (4 ms) | 8002: UP (27 ms) | 8003: SLOW (846 ms)
[21:12:40] Round 26 | 8001: UP (26 ms) | 8002: UP (16 ms) | 8003: SLOW (818 ms)
[21:12:43] Round 27 | 8001: UP (6 ms) | 8002: UP (6 ms) | 8003: SLOW (826 ms)
[21:12:46] Round 28 | 8001: UP (6 ms) | 8002: UP (7 ms) | 8003: SLOW (839 ms)
[21:12:49] Round 29 | 8001: UP (4 ms) | 8002: UP (5 ms) | 8003: SLOW (818 ms)
[21:12:52] Round 30 | 8001: UP (25 ms) | 8002: UP (16 ms) | 8003: SLOW (817 ms)
[21:12:55] Round 31 | 8001: UP (9 ms) | 8002: UP (7 ms) | 8003: SLOW (818 ms)

Explanation of Changes Observed

1.  Rounds 01–06 (21:11:03 – 21:11:21): Services 8001 and 8002 both report UP
    with fast response times (4–28 ms, well under the 500 ms threshold). Service
    8003 reports DOWN because its server process was stopped before the monitor
    started.
2.  Rounds 07–12 (21:11:24 – 21:11:50): Service 8002 changes from UP to DOWN
    because I stopped it using Ctrl+C, causing httpx to fail with a connection
    error (ConnectError). Meanwhile, 8001 remains UP.
3.  Rounds 13–24 (21:11:55 – 21:12:34): After restarting service 8002, it
    immediately recovers to UP (41 ms on the initial request, then 6–29 ms).
4.  Rounds 25–31 (21:12:37 – 21:12:55): I started service 8003 with
    HEALTH_DELAY=0.8 (waiting 0.8 seconds before answering /health). Because its
    response time (817–846 ms) exceeds 500 ms while staying under the 1.5 s
    timeout, its state changes from DOWN to SLOW.

Step 4 · Requiring Consecutive Failures Before Declaring DOWN

Updated Monitor Output (Verification)

[21:19:48] Round 01 | 8001: UP (14 ms) | 8002: UP (27 ms) | 8003: SLOW (807 ms)
[21:19:51] Round 02 | 8001: UP (5 ms) | 8002: UP (19 ms) | 8003: SLOW (818 ms)
[21:19:54] Round 03 | 8001: UP (5 ms) | 8002: UP (4 ms) | 8003: SLOW (806 ms)
[21:19:57] Round 04 | 8001: UP (26 ms) | 8002: UP (17 ms) | 8003: SLOW (819 ms)
[21:20:00] Round 05 | 8001: UP (26 ms) | 8002: MISSED (1/3) | 8003: SLOW (809 ms)
[21:20:04] Round 06 | 8001: UP (4 ms) | 8002: MISSED (2/3) | 8003: SLOW (822 ms)
[21:20:08] Round 07 | 8001: UP (24 ms) | 8002: DOWN | 8003: SLOW (819 ms)
[21:20:13] Round 08 | 8001: UP (31 ms) | 8002: DOWN | 8003: SLOW (808 ms)
[21:20:17] Round 09 | 8001: UP (7 ms) | 8002: UP (37 ms) | 8003: SLOW (829 ms)
[21:20:20] Round 10 | 8001: UP (23 ms) | 8002: UP (8 ms) | 8003: SLOW (818 ms)
[21:20:23] Round 11 | 8001: UP (6 ms) | 8002: UP (6 ms) | 8003: SLOW (809 ms)
[21:20:26] Round 12 | 8001: UP (17 ms) | 8002: UP (12 ms) | 8003: SLOW (809 ms)

In the updated monitor.py, each service has a consecutive-failure counter
(fail_counts). When 8002 was stopped in Round 05, it reported MISSED (1/3) and
MISSED (2/3) in Rounds 05–06 instead of immediately jumping to DOWN. Only on the
third consecutive failure (Round 07) did it become DOWN, and when restarted in
Round 09, its counter reset to 0 and it returned to UP.

Design Choices and Trade-offs

1.  Choice of Timeout (TIMEOUT_SEC = 1.5 seconds):

      - Why this value: Healthy /health responses take 4–40 ms, while slow
        responses are defined as > 500 ms (e.g., 800 ms in our test). Setting
        the timeout to 1.5 s (1500 ms) gives enough margin to distinguish
        genuinely slow services from dead ones.
      - What we gain: We can reliably receive and classify SLOW responses
        between 500 ms and 1500 ms without prematurely timing them out as
        failures, while still bounding how long a hung request can block the
        monitor.
      - What we lose: A service that is hung or frozen still forces the monitor
        to wait 1.5 s before moving on, and an extremely slow service (e.g.,
        > 1.5 s) will be counted as a failed check rather than SLOW.

2.  Choice of Consecutive Failure Threshold (FAIL_THRESHOLD = 3 checks):

      - Why this value: Since checks run every 2 seconds, requiring 3
        consecutive misses ensures a service must fail continuously for roughly
        6–10 seconds before being declared DOWN, rather than reacting to a
        single transient glitch.
      - What we gain: Much fewer false alarms (false positives) caused by
        momentary network packet loss, brief CPU spikes, or rapid service
        restarts.
      - What we lose: Slower detection of real outages—when a service genuinely
        crashes, the monitor waits through 3 failed rounds (~6+ seconds) before
        marking it DOWN.


---


