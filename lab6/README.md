# Lab Assignment 6 - Exam Events

**Name:** محمود كسبة

**Student ID:** 120220219

**Instructor:** Esraa Ferwana

When an exam is booked, the scheduler publishes an event to RabbitMQ. One consumer emails the students and another one updates the timetable.

## Files

- `room_service.py` - room booking, port 8001 (Assignment 5)
- `exam_service.py` - exam scheduler, port 8002, publishes `exam.scheduled`
- `exams.py`, `make_exams.py` - client and csv maker (Assignment 5)
- `messaging.py` - RabbitMQ code (exchange, queues, publish, consume)
- `notifier.py` - sends the emails (writes them in outbox.log)
- `timetable.py` - saves the exams in timetable.json
- `peek_dead.py` - shows what is in a dead-letter queue
- `check_timetable.py` - checks that every exam is in the timetable once
- `send_bad_event.py` - sends a broken message for testing
- `observability.py`, `analyze_logs.py` - from Lab 4 / Assignment 5

## How to run

```
docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:3-management
pip install fastapi uvicorn httpx pika
```

Each of these in its own terminal:
```
LOG_FILE=rooms.log uvicorn room_service:app --port 8001
LOG_FILE=exams.log uvicorn exam_service:app --port 8002
python timetable.py
WORKER=A NOTIFY_FAIL_RATE=0.3 NOTIFY_DELAY=0.5 python notifier.py
WORKER=B NOTIFY_FAIL_RATE=0.3 NOTIFY_DELAY=0.5 python notifier.py
```

Then:
```
python make_exams.py 34 exams.csv
python exams.py schedule-batch exams.csv
python send_bad_event.py
python peek_dead.py exam_notifications.dead
python peek_dead.py timetable.dead
python check_timetable.py
```

In PowerShell, set the variables first: `$env:WORKER="A"; $env:NOTIFY_FAIL_RATE="0.3"; $env:NOTIFY_DELAY="0.5"; python notifier.py`

## 1. Publishing the event

After the exam is saved, `exam_service.py` publishes a persistent message to the topic exchange `exams`. Each message has its own `message_id`.

If RabbitMQ is down, the exam is still booked and the error is logged:
```
OK 201  BSWE4200-MID booked in C301 on 2027-01-18 slot 2   [request 667473e06f28]

{"level": "ERROR", "service": "exams", "request_id": "667473e06f28", "message": "event NOT published", "exam_id": "BSWE4200-MID", "error": "AMQPConnectionError"}
```

The scheduler doesn't wait for the consumers. I stopped both of them and booking still worked, with 1 message waiting in each queue. In the batch, the scheduler answered in 18.6 ms (p50), while the emails took about 30 s.

## 2. The two consumers

Each consumer has its own durable queue, so both get a copy of every event:
- `exam_notifications` for the notifier. I run two copies (A and B) that share this queue.
- `timetable` for the timetable.

## 3. Reliability

This is in `consume()` in `messaging.py`, and both consumers use it.

- **Ack:** sent only after the work is done. If a worker stops, the message goes to another one.
- **Retry:** waits 0.5 s, then 1 s, and puts the message back in the queue.
- **Dead-letter queue:** a message goes to `<queue>.dead` after 3 failed attempts, or directly if it is broken.
- **Duplicates:** handled ids are saved, so a message that comes again is skipped.

To test duplicates I ran the notifier with `CRASH_AFTER_SEND=1`, so it crashed after sending and before the ack. The next worker got the same message and skipped it:
```
[A] CRASH after sending, before the ack
13:51:36 [A] a62258f0 BSWE4100-FIN already handled, ack without doing it again

emails for BSWE4100-FIN in outbox.log: 1
```

## 4. Results

34 exams with a 30% fail rate, and I stopped notifier B after the first 10 emails. 32 were booked and 2 were rejected on purpose (too many students, and the date 2027-02-30).

```
schedule-batch: {'new': 32, 'replayed': 0, 'rejected': 2, 'unknown': 0}
```

| Worker | Emails sent | Failed attempts |
|---|---|---|
| A | 26 | 13 |
| B (stopped) | 4 | 3 |
| Total | 30 | 16 |

30 emails + 2 in the dead-letter queue = 32 events. No email was sent twice. When I stopped B it had one message waiting for a retry (ITSE4554-FIN), and A sent it.

Dead-letter queues:
```
$ python peek_dead.py exam_notifications.dead
  1. reason=rejected  attempts=1  b'{not json at all'
  2. reason=rejected  attempts=3  b'{"message_id": "3c2af456368046639d9b8e42a17ebbb7", "type": "exam.scheduled", ...
  3. reason=rejected  attempts=3  b'{"message_id": "04ed0879d8874605ae1ee804793329a8", "type": "exam.scheduled", ...
3 message(s) in exam_notifications.dead

$ python peek_dead.py timetable.dead
  1. reason=rejected  attempts=1  b'{not json at all'
1 message(s) in timetable.dead
```

The broken message is in both because each queue got a copy. The other two are ITSE1436-MID and COMP4552-FIN, which failed 3 times.

Timetable check:
```
$ python check_timetable.py
booked exams: 32, rows in timetable: 32, days: 6
missing: 0 []
more than once: 0 []
in timetable but not booked: 0 []
```

All 32 exams are there, even the 2 that were not emailed, because the timetable has its own queue.

## Logs of one retried event

ITSE4839-FIN failed twice and was sent on the 3rd attempt:
```
exams.log
{"time": "2026-12-25T13:50:41.156", "level": "INFO", "service": "exams", "request_id": "d62760c4c5ac", "message": "event published", "exam_id": "ITSE4839-FIN", "message_id": "c085982c597149fa92fa2b483a07ab85"}

timetable
13:50:41 [timetable] c085982c ITSE4839-FIN done (attempt 1)

notifier A
13:50:53 [A] c085982c ITSE4839-FIN attempt 1 failed (mail server not answering), retry in 0.5 s
13:51:04 [A] c085982c ITSE4839-FIN attempt 2 failed (mail server not answering), retry in 1.0 s
13:51:08 [A] c085982c ITSE4839-FIN done (attempt 3)

outbox.log
13:51:08 A c085982c597149fa92fa2b483a07ab85 to the 29 students of ITSE4839: ITSE4839-FIN on 2027-01-10 slot 4 in A102
```

The time between attempts is longer than the wait because the message goes back to the end of the queue.
