# Lab 6 - Asynchronous Task Queues and Messaging

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

Files in lab6:
- **copied from lab5:** `observability.py`, `courses_service.py`, `uni.py`, `analyze_logs.py`.
- **updated:** `enrollment_service.py` now publishes an event after each new enrollment.
- **new for the lab:** `messaging.py`, `notifier.py`, `send_events.py`, `peek_dead.py`.
- **challenge:** `stats.py` and `dlq_requeue.py`. `notifier.py` is now idempotent.

RabbitMQ: `docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:3-management`

---

## Read the code

**1. Where in handle is the message acked, and why there and not at the start?**
At the end, `ch.basic_ack(method.delivery_tag)` after `send_email` worked. If we acked at the start and the worker stopped before sending, the broker would already have deleted the message, so the email would be lost. Acking after the work means a message is only deleted when the email is really sent.

**2. What does basic_qos(prefetch_count=1) change when two workers share a queue?**
Each worker gets only one message that is not acked yet, and the next one comes only after it acks. So a busy worker doesn't collect a lot of messages while the other one is free, and the work is shared fairly. Also when a worker stops, only one message is in its hands.

**3. Why is a message that is not JSON rejected at once, while a mail-server error is retried?**
A broken message will be broken every time, so trying again only wastes time and blocks the queue. It goes straight to the dead-letter queue for a person to look at. A mail server error is temporary, so the same message can work later, and it is worth retrying.

**4. Why is the retry published to the queue directly (exchange="") and not to the university exchange?**
If we published to `university`, the message would go to every queue bound to `enrollment.*`, not only to ours. Another subscriber (like stats) would get it again and count it twice. With `exchange=""` and `routing_key=QUEUE` the retry goes only to `notifications`.

---

## Experiment 1 - Two workers share one queue

Workers A and B with `NOTIFY_DELAY=0.5`, then `python send_events.py 20`:

```
A: 10   B: 10   lines in outbox.log: 20   different message ids: 20
```

**How many emails did each worker send? Was any event sent twice, or not at all?**
Each worker sent 10. There were 20 lines and 20 different ids, so every event was sent exactly once, none twice and none missing. They took turns: A took the even events and B the odd ones.

**What did the Ready and Unacked columns show?**
I looked a few times while they worked:

```
notifications   Ready 16   Unacked 2
notifications   Ready 10   Unacked 2
notifications   Ready  4   Unacked 2
notifications   Ready  0   Unacked 0
```

Ready went down while the workers took messages, and Unacked was always 2, one message for each worker because of `prefetch_count=1`. At the end both were 0.

**Stop worker B and publish 20 more. What changes? What would you do if the emails arrived too slowly?**
Now A sends all 20 (A: 30, B: 10 in total), and nothing is lost. But it takes about two times longer: 20 events took 5.9 s with two workers and 10.3 s with A alone. If the emails are too slow, I would start more workers on the same queue. They share the work, so more workers means faster, without changing anything in the Enrollment Service.

---

## Experiment 2 - A worker stops in the middle

`NOTIFY_DELAY=2`, published 10 events, and pressed Ctrl+C on worker A while it was working:

```
--- A
13:27:51 [A] sent 0dd33347 to 120200002 (BSWE3311)
13:27:53 [A] sent 36788591 to 120200004 (BSWE4123)
13:27:53 [A] stopped
--- B
13:27:51 [B] sent 137e8da7 to 120200001 (BSWE4123)
13:27:53 [B] sent edebd32a to 120200003 (BSWE4321)
13:27:55 [B] sent a84d9ee4 to 120200005 (BSWE3311)
13:27:57 [B] sent 606a72cd to 120200006 (BSWE4321)
13:27:59 [B] sent 30e16fb8 to 120200007 (BSWE4123)
...
13:28:05 [B] sent c854535a to 120200010 (BSWE4123)

lines in outbox.log: 10    different ids: 10
```

**How many emails were sent? Was any event lost? Which worker sent the event that A was working on?**
10 emails, with 10 different ids, so nothing was lost. After sending event 4, A took event 6 (`606a72cd`) and was sleeping in `send_email` when I stopped it. A didn't send it. B sent it at 13:27:57.

**What did the broker do with that message, and which line made it possible?**
A had not acked event 6, so when A's connection closed, the broker put the message back in the queue (Ready) and gave it to B. The line that made it possible is `ch.basic_ack(method.delivery_tag)` at the end of `handle`. The ack is sent only after the email, so a message that is not finished stays in the broker. This is at-least-once delivery.

---

## Experiment 3 - The Enrollment Service publishes events

I added the publish lines at the end of `enroll()` in `enrollment_service.py`, after `log.info("student enrolled", ...)`.

**Step 1:** two enrollments, and the worker sent two emails:
```
OK 201  120201234 enrolled in BSWE4321   [request 2a46fa272c96]
OK 201  120205678 enrolled in BSWE4321   [request f15caee76e0c]
outbox.log:
13:28:30 A c8d38ca42b544284bf7d3f9ac9aef8c9 to 120201234: enrolled in BSWE4321
13:28:30 A 800971bc620046aa8acfffaef8f2ea53 to 120205678: enrolled in BSWE4321
```

**Step 2 (worker stopped):** five more enrollments, all `OK 201` right away. The management page showed `notifications Ready 5 Unacked 0`. When I started the worker again, it sent the 5 emails in about one second.

**Step 3 (broker stopped):**
```
OK 201  120219999 enrolled in BSWE4321   [request 8f1e5862ec9c]
enrollment.log:
{"level": "ERROR", "service": "enrollment", "request_id": "8f1e5862ec9c", "message": "event NOT published", "error": "AMQPConnectionError"}
```

**With the worker stopped, what did the students see, and where were the five events?**
The students saw nothing different: `OK 201`, as fast as before, because the service doesn't wait for the email. The five events were kept in the `notifications` queue in RabbitMQ (Ready = 5) until a worker came back. This is decoupling in time: the sender and the worker don't need to run at the same time.

**With the broker stopped, what did the student see, what did enrollment.log say? Why will that email never be sent, and how would the outbox pattern fix it?**
The student still got `OK 201` and was enrolled, because publishing is in a try/except. But enrollment.log has `event NOT published` with `AMQPConnectionError`. After I started the broker again, the student's email was never sent (0 lines for 120219999 in outbox.log). The event was never in RabbitMQ, and the service doesn't try again: it only logged the error and forgot it. Saving the enrollment and publishing the event are two separate steps, and only the first one worked.

The outbox pattern fixes this. The service saves the event in an "outbox" table in the same database, in the same transaction as the enrollment, so both are saved or neither. A separate relay process then reads the outbox and publishes the events to RabbitMQ. It deletes or marks an event only after the broker accepted it. If the broker is down, the event waits in the outbox and is published when the broker comes back.

(I also saw that the worker itself crashed when the broker shut down, with `ConnectionClosedByBroker`, so it has to be started again.)

**Follow one enrollment with analyze_logs.py --id. Which message_id did it publish?**
```
$ python analyze_logs.py client.log enrollment.log courses.log --id 2a46fa272c96
13:28:30.513  courses    INFO  request                {"method": "GET", "path": "/courses/BSWE4321", "status": 200, "duration_ms": 1.8}
13:28:30.514  enrollment INFO  called courses service {"code": "BSWE4321", "status": 200, "duration_ms": 6.0}
13:28:30.515  enrollment INFO  student enrolled       {"student_id": "120201234", "code": "BSWE4321", ...}
13:28:30.522  enrollment INFO  event published        {"message_id": "c8d38ca42b544284bf7d3f9ac9aef8c9"}
13:28:30.523  enrollment INFO  request                {"method": "POST", "path": "/enrollments", "status": 201, "duration_ms": 17.6}
13:28:30.525  client     INFO  request                {"method": "POST", "path": "/enrollments", "status": 201, "attempts": 1, ...}
```
It published `c8d38ca42b544284bf7d3f9ac9aef8c9`, and the same id is in outbox.log:
```
13:28:30 A c8d38ca42b544284bf7d3f9ac9aef8c9 to 120201234: enrolled in BSWE4321
```

---

## Experiment 4 - Temporary failures and poison messages

One worker with `NOTIFY_FAIL_RATE=0.4` and `NOTIFY_DELAY=0.1`, then `python send_events.py 10 --poison`.

**Copy the worker lines of one event that needed retries. How long did it wait between attempts?**
```
13:29:21 [A] 8f0a7430 attempt 1 failed (mail server not answering); retry in 0.5 s
13:29:25 [A] 8f0a7430 attempt 2 failed (mail server not answering); retry in 1.0 s
13:29:30 [A] sent 8f0a7430 to 120200001 (BSWE4123)
```
The worker waited 0.5 s after the first failure and 1.0 s after the second (`0.5 * 2 ** (attempt - 1)`, it doubles each time). In real time the attempts were about 4-5 s apart, because the retry is published at the end of the queue and waits behind the other messages.

**How many emails were finally sent? Which messages are in notifications.dead, and with which reason?**
9 emails were sent out of 10 events. `peek_dead.py` shows:
```
  1. reason=rejected  attempts=1  b'{this is not JSON'
  2. reason=rejected  attempts=3  b'{"message_id": "2a46e1e4ceeb4c4589f90eb29275f959", "type": "enrollment'
2 message(s) in notifications.dead
```
The poison message was rejected at once (attempts=1). Event `2a46e1e4` failed 3 times, which is MAX_ATTEMPTS, so it was rejected too. Both have the reason `rejected` because the worker did `basic_nack(requeue=False)`.

**Set MAX_ATTEMPTS=1 and repeat. What changes? Which value would you choose for a real mail server?**
With `MAX_ATTEMPTS=1` there are no retries. Only 6 emails were sent, and the dead-letter queue got 5 messages (4 events that failed one time + the poison message). Every temporary error goes straight to the dead queue, even if a second try would have worked.

For a real mail server I would choose about 5. Mail server problems are usually short, and with the doubling wait, 5 attempts give it 0.5 + 1 + 2 + 4 = 7.5 s to come back. A very big number would keep retrying a message that will never work.

---

## Challenge

### 1. An idempotent worker

**Before the change:** published 6 events, ran a worker with `CRASH_AFTER_SEND=3`, then started it again:
```
13:29:52 [A] sent b6fba339 to 120200001 (BSWE4123)
13:29:52 [A] sent 7efa90f0 to 120200002 (BSWE3311)
13:29:53 [A] CRASH after sending, before the ack
--- started again ---
13:29:53 [A] sent 037ef299 to 120200003 (BSWE4321)     <- sent a second time
13:29:53 [A] sent ac5f9ba8 to 120200004 (BSWE4123)
...
lines in outbox.log: 7    different ids: 6    (037ef299 is there two times)
```
The worker wrote the third email to outbox.log, then crashed before the ack. The broker never got the ack, so it gave the message again to the new worker, and it sent the same email a second time. At-least-once means no email is lost, but one can be sent twice.

**The change in notifier.py:**
- `remember(message_id)` writes the id to `sent_ids.txt` right after the email is sent, before the ack.
- At the start of `handle`, `already_sent(message_id)` checks the ids. If the id is there, the worker acks the message without sending.
- The file is read again when an id is not found, so a worker also knows the ids sent by another worker.

**After the change:** the same test
```
13:30:12 [A] sent 473af632 to 120200001 (BSWE4123)
13:30:12 [A] sent 807ca164 to 120200002 (BSWE3311)
13:30:13 [A] CRASH after sending, before the ack
--- started again ---
13:30:13 [A] 34a0669b was already sent, ack without sending again
13:30:13 [A] sent 8d77e7e7 to 120200004 (BSWE4123)
...
lines in outbox.log: 6    different ids: 6
```
Now each email is sent once. The message still came again, but the worker recognized it and just acked it. At-least-once delivery plus an idempotent worker gives the effect of exactly-once.

### 2. Publish-subscribe

`stats.py` has its own queue `stats`, also bound to `enrollment.*`. I ran it with two notifiers and published 20 events:
```
A: 10   B: 10   emails: 20   events seen by stats: 20
13:30:35 [stats]  20 events | BSWE3311: 7, BSWE4123: 7, BSWE4321: 6

bindings of the exchange 'university':
university  notifications  enrollment.*
university  stats          enrollment.*
```

**Why do the notifiers share the events while stats receives all of them?**
The `university` exchange puts a copy of every event in each queue that is bound to it. There are two queues, so each event is copied two times, one to `notifications` and one to `stats`. A and B both read from the same queue, `notifications`, so they compete for its messages, and each message goes to only one of them (work queue). `stats` is alone on its own queue, so it gets its copy of every event (publish-subscribe). The Enrollment Service didn't change at all to add this new subscriber.

### 3. Bonus - dlq_requeue.py

It reads `notifications.dead`, publishes every message that is valid JSON with the needed fields back to `notifications` (x-attempt starts again from 1), and leaves the poison messages where they are:
```
$ python dlq_requeue.py
moved back   4232de1b to 120200001 (BSWE4123)
moved back   89d5cc80 to 120200004 (BSWE4123)
moved back   843e8114 to 120200008 (BSWE3311)
moved back   78c29e62 to 120200009 (BSWE4321)
left in dead b'{this is not JSON'
4 moved back to notifications, 1 poison message(s) left in notifications.dead

$ python peek_dead.py
  1. reason=rejected  attempts=1  b'{this is not JSON'
1 message(s) in notifications.dead
```
Then the worker sent those 4 emails.
