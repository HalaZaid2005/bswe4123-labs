# Lab 6: Asynchronous Task Queues and Messaging

- **Name:** Hala Zuhair Zaid

---

## Part B · Read the Code Questions (`messaging.py`, `notifier.py`, `send_events.py`)

1. **Where in `handle` is the message acked, and why there and not at the start?**
   The message is acknowledged at the very end of `handle` via `ch.basic_ack(method.delivery_tag)` only after `send_email(event)` finishes successfully. If it were acked at the start and the worker crashed mid-processing, the message would be deleted from RabbitMQ and permanently lost.
2. **What does `basic_qos(prefetch_count=1)` change when two workers share a queue?**
   It tells RabbitMQ not to give a worker more than 1 unacknowledged message at a time. This ensures fair dispatching: work is distributed evenly according to how fast each worker finishes, rather than round-robin dumping a large batch into one worker's buffer.
3. **A message that is not JSON is rejected at once, while a mail-server error is retried. Why treat them differently?**
   - Non-JSON payloads are **poison messages** (permanent malformed data bugs); retrying them will never succeed and will endlessly crash workers, so they are immediately nacked with `requeue=False` to the dead-letter queue.
   - Mail-server errors are **transient network/infrastructure failures**; waiting and retrying with exponential backoff often succeeds once the remote server recovers.
4. **Why is the retry published to the queue directly (`exchange=""`) and not to the `university` exchange?**
   Publishing to `exchange=""` with `routing_key=QUEUE` places the retried message directly back into the specific `notifications` queue for retry, without re-evaluating topic bindings on the `university` exchange (which would erroneously duplicate the message to all other bound consumers).

---

## Experiment 1 · Two Workers Share One Queue

- **Counts per worker for 20 events:**
  ```powershell
  (Select-String ' A ' outbox.log).Count ; (Select-String ' B ' outbox.log).Count
  # Output: 10 ; 10
  ```
  - Worker A sent **10** emails, and Worker B sent **10** emails. No event was sent twice and none was lost.
- **Management page (`Ready` and `Unacked`):**
  While processing, `Unacked` showed `2` (1 in-flight message per active worker due to `prefetch_count=1`), and `Ready` showed the remaining backlog counting down to 0.
- **After stopping Worker B:**
  Worker A processed all **20** subsequent messages alone.
- **What to do if emails arrive too slowly?**
  Scale horizontally by launching additional worker instances (`Worker C`, `Worker D`, etc.) to consume concurrently from the shared `notifications` queue.

---

## Experiment 2 · A Worker Stops in the Middle

- **Output verification:**
  ```powershell
  (Get-Content outbox.log).Count                                                # Output: 10
  (Get-Content outbox.log | ForEach-Object { ($_ -split ' ')[2] } | Select-Object -Unique).Count # Output: 10
  ```
  - Total emails sent: **10** lines, **10** unique message IDs. No event was lost.
  - The event Worker A was processing when stopped (`1a2187eb`) was automatically reassigned and successfully sent by **Worker B**.
- **Broker behavior & enabling line:**
  When Worker A was interrupted with `Ctrl+C`, its TCP socket closed while holding an unacknowledged message. RabbitMQ detected connection closure and automatically returned that unacked message back to the `notifications` queue. Worker B then consumed it. This was made possible by:
  `ch.basic_ack(method.delivery_tag)` (acknowledging only *after* work succeeds).

---

## Experiment 3 · The Enrollment Service Publishes Events

- **Worker stopped:**
  Students received `OK 201 Created` immediately with zero delay. The 3 events remained safely queued as `Ready` messages inside RabbitMQ. When the worker was restarted, it drained the queue and sent all 3 emails instantly.
- **Broker stopped (`docker stop rabbitmq`):**
  The student still received `OK 201 Created` because the enrollment logic succeeded in-memory, but `enrollment.log` recorded `event NOT published: AMQPConnectionError`. That email is lost because the event was never buffered persistently.
  - *Outbox Pattern fix:* Instead of publishing directly over the network during the HTTP request, write the event into an `outbox` table in the database within the exact same atomic transaction as the enrollment. A reliable background CDC/relay process then reads the outbox table and publishes events to RabbitMQ with guaranteed delivery.
- **Trace correlation:**
  Request `2ae0aeb78363` published event `message_id = a866e26d27e04c51aaf2641a61ddb157`, which matched the exact entry in `outbox.log`: `17:05:20 A a866e26d... to 120201111: enrolled in BSWE4321`.

---

## Experiment 4 · Temporary Failures and Poison Messages

### Worker Output with `NOTIFY_FAIL_RATE = 0.4` and `--poison`

```text
17:10:26 [A] sent 92c01a64 to 120200001 (BSWE4123)
17:10:26 [A] e8a3109d attempt 1 failed (mail server not answering); retry in 0.5 s
17:10:26 [A] sent 702d641e to 120200003 (BSWE4321)
17:10:27 [A] sent dfd802c3 to 120200004 (BSWE4123)
17:10:27 [A] 4aff0ba5 attempt 1 failed (mail server not answering); retry in 0.5 s
17:10:27 [A] sent 802df424 to 120200006 (BSWE4321)
17:10:27 [A] sent 31d13f87 to 120200007 (BSWE4123)
17:10:27 [A] d0dcbda9 attempt 1 failed (mail server not answering); retry in 0.5 s
17:10:28 [A] sent df4af3bd to 120200009 (BSWE4321)
17:10:28 [A] sent e8a3109d to 120200002 (BSWE3311)
17:10:28 [A] ca2076bb attempt 1 failed (mail server not answering); retry in 0.5 s
17:10:29 [A] POISON message, moved to notifications.dead: b'{this is not JSON'
17:10:29 [A] sent 4aff0ba5 to 120200005 (BSWE3311)
17:10:29 [A] sent d0dcbda9 to 120200008 (BSWE3311)
17:10:29 [A] sent ca2076bb to 120200010 (BSWE4123)
```

### Dead-Letter Queue Inspection (`peek_dead.py`)

```text
  1. reason=rejected  attempts=1  b'{this is not JSON'
1 message(s) in notifications.dead
```

- **Wait time between retries:** First retry backed off for `0.5 s` (`wait = 0.5 * 2 ** 0`). If it failed again, attempt 2 waited `1.0 s`.
- **Messages in `notifications.dead`:** Exactly 1 poison message with `reason=rejected` because it failed JSON parsing. All 10 valid events succeeded after retry.
- **`MAX_ATTEMPTS = 1` vs. production mail server:**
  With `MAX_ATTEMPTS=1`, any single transient network glitch immediately discards the message into the dead-letter queue without retry. For a production mail server, `MAX_ATTEMPTS = 3` to `5` with exponential backoff is preferred because transient network/SMTP timeouts frequently resolve within a few seconds.

---

## Challenge · Duplicates and Pub-Sub

1. **Idempotent Worker (`sent_ids.txt`):**
   When `CRASH_AFTER_SEND = 3` terminated the worker after writing the 3rd email but before acking, RabbitMQ redelivered the 3rd message upon restart. With `sent_ids.txt` tracking, the worker detected that `message_id` had already been processed, printed `SKIPPING already sent email`, and acked without double-sending. Total emails written to `outbox.log` remained exactly 1 per event.
2. **Publish-Subscribe (`stats.py`):**
   - The two `notifier.py` workers bind to the **same** `notifications` queue, acting as competing consumers where each message is handled by only one worker.
   - `stats.py` binds its own **separate queue (`stats`)** to `enrollment.*` on the `university` topic exchange. RabbitMQ fans out a copy of every matching event to both queues, allowing `stats` to observe 100% of the events while the notifiers share the workload.