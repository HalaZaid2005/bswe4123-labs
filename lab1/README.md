# Lab 1: Setting Up and First Contact with Distribution

- **Name:** Hala Zuhair Zaid 
- **Partner:** None (completed individually)
- **Setup used:** Fallback setup on a single machine — Service 1 running on `http://localhost:8000` and Service 2 running on `http://localhost:8001`.

---

## Experiment 1 · Your first distributed system

- **Host name:** `HalaZuhair`
- **Round-trip time:** `2.6 ms`
- **What each process knows about the other, and how they share information:**
  The server (`service.py`) and the client (`client.py`) are two separate, independent processes that do not share memory or variables. The server does not know anything about the client in advance; it simply listens for incoming HTTP requests on port `8000`. The client only knows the server's URL (`http://localhost:8000`). They communicate and exchange information exclusively by sending HTTP requests and receiving JSON responses over the network stack.

---

## Experiment 2 · From your machine to your partner's

- **Host that answered:** `HalaZuhair` (running the second service instance on port `8001` via the fallback setup).
- **Code changes and location transparency:**
  I did not have to change a single line inside `client.py` or `service.py`. I only changed the URL argument passed in the terminal (`http://localhost:8001` instead of `http://localhost:8000`). This demonstrates **location transparency**: the client interacts with the service in the exact same way regardless of where the service is located, although passing the host/port explicitly in the command means the physical address is still visible to the caller unless a naming or discovery layer is added.

---

## Experiment 3 · Latency is not zero

| Target | p50 (ms) | p95 (ms) | max (ms) |
| :--- | :---: | :---: | :---: |
| `localhost` (`http://localhost:8000`) | 6.9 | 11.0 | 2046.4 |
| `partner's machine` (fallback `http://localhost:8001`) | 1.5 | 5.0 | 2017.5 |

- **How many times slower is the partner's machine at p50?**
  Because I used the local fallback setup where both services run on the same computer, there is no real network hop between two separate machines. In this run, the second instance on port `8001` actually responded faster at `p50` (`1.5 ms` vs. `6.9 ms`, which is about `0.22x` as slow, or `4.6x` faster), simply due to local OS scheduling and CPU cache warm-up differences.
- **Why is p95 higher than p50, and why report percentiles instead of only the average?**
  `p50` (the median) shows the typical response time experienced by half of the requests, whereas `p95` captures the tail latency (the slowest 5% of requests), which includes occasional delays from OS scheduling or connection establishment. We report percentiles instead of just the mean (average) because extreme outliers—such as the `max` values of `2046.4 ms` and `2017.5 ms` seen during the initial connection setup—pull the average upward and hide what a normal request looks like, while an average alone can mask rare, severe slowdowns.

---

## Experiment 4 · There is no global clock

- **Three estimated offsets (`localhost:8001`):**
  1. `+0.2 ms` (Round trip: `3.6 ms`)
  2. `+0.1 ms` (Round trip: `3.8 ms`)
  3. `+0.1 ms` (Round trip: `4.3 ms`)
- **Are the two clocks clearly different, or within the noise?**
  The differences (`+0.1 ms` to `+0.2 ms`) are completely within measurement noise. Both processes run on the same physical machine and read the exact same system clock, so there is no real clock skew between them.
- **One situation where assuming equal request and reply times would be wrong:**
  If the network path is asymmetric—for example, if the outgoing request path is congested or carries a large payload while the reply returns quickly over an uncongested path (or if the server does heavy processing before reading its clock)—then the server will not read its clock at the exact midpoint of the round trip, making the offset estimate inaccurate.

---

## Experiment 5 · Partial failure: slow or dead?

- **5a · What the client printed when the service stopped, and what happened when it came back:**
  While running `python measure.py http://localhost:8001 20 2 0.3` and stopping the server with `Ctrl+C`, request 4 timed out and printed:
  `request 4: no answer within 2.0 s`
  Once I restarted the server, the remaining requests succeeded immediately, giving a final summary of `Succeeded: 19 of 20  Failed: {'timeout': 1}`. *(If the server stays completely closed before a new connection is opened, the client prints `cannot connect (is the service running?)` with a `connection refused` error).*
- **5b · How long the client waited without a timeout vs. with a 2-second timeout:**
  - **Without a timeout (`none`, 5 s delay):** Each of the 2 requests waited for the full 5-second server delay plus local overhead (`p50 = 6026.0 ms`, `max = 7047.6 ms`, taking ~13 seconds in total), and both succeeded (`Succeeded: 2 of 2  Failed: 0`).
  - **With a 2-second timeout (`2`, 5 s delay):** Each request waited only 2.0 seconds before giving up and printed `request 1: no answer within 2.0 s` and `request 2: no answer within 2.0 s`, finishing in about 4 seconds with `Succeeded: 0 of 2  Failed: {'timeout': 2}`.
- **Difference between a stopped service and a slow one from the client's point of view, and chosen timeout:**
  From the client's perspective, a request that times out (`TimeoutException`) looks identical whether the server has crashed/frozen mid-request or is simply too slow to reply in time. Only an immediate `ConnectError` (`connection refused`) confirms that no process is listening on that port. For this lightweight `/info` service—which normally responds in under `10 ms`—I would choose a timeout of **`1.0` to `2.0` seconds**: it is generous enough to tolerate brief local spikes or warm-ups without failing prematurely, yet short enough to detect a hung or slow service quickly instead of blocking the client indefinitely.