# Lab Assignment 6 - Exam Events

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

## Files

- `room_service.py`, `exam_service.py`, `exams.py`, `make_exams.py`: from Assignment 5. The Exam Scheduler now publishes an `exam.scheduled` event after each booking.
- `messaging.py`: the RabbitMQ part (exchange, queues, dead-letter queues, publish and consume).
- `notifier.py`: first consumer, writes an "email" to the students in outbox.log.
- `timetable.py`: second consumer, keeps the exams of each day in timetable.json.
- `peek_dead.py`, `check_timetable.py`, `send_bad_event.py`: for testing.

## How to run

```
docker run -d --name rabbitmq -p 5672:5672 -p 15672:15672 rabbitmq:3-management
pip install fastapi uvicorn httpx pika
```

Then each one in its own terminal:

```
LOG_FILE=rooms.log uvicorn room_service:app --port 8001
LOG_FILE=exams.log uvicorn exam_service:app --port 8002
python timetable.py
WORKER=A NOTIFY_FAIL_RATE=0.3 NOTIFY_DELAY=0.5 python notifier.py
WORKER=B NOTIFY_FAIL_RATE=0.3 NOTIFY_DELAY=0.5 python notifier.py
python make_exams.py 34 exams.csv
python exams.py schedule-batch exams.csv
python send_bad_event.py
python peek_dead.py exam_notifications.dead
python check_timetable.py
```

## What I did

1. After a booking works, the Exam Scheduler publishes a persistent `exam.scheduled` event with a new message_id to the topic exchange `exams`. The publish is in try/except, so if RabbitMQ is down the exam is still scheduled and the error is only logged. The scheduler doesn't wait for the consumers. In exams.log each POST /exams took about 60-90 ms, while sending all the emails took more than a minute.

2. Each consumer has its own durable queue bound to `exam.scheduled`, so both get every event. The two notifiers share the same queue, so they split the work between them.

3. Both consumers use the same `consume()` in messaging.py:
   - ack only after the work is done
   - on a temporary error, retry after 0.5 s and then 1 s
   - after 3 failed attempts, or if the message is broken, send it to the dead-letter queue
   - skip a message_id that was already handled (the notifier saves the ids in notifier_ids.txt, the timetable saves them inside timetable.json with the row)

## Results of step 4

34 exams with 30% email failures. 32 were booked, and 2 were wrong on purpose and got 422. I stopped notifier B in the middle, after 10 emails had been sent in total.

```
schedule-batch: {'new': 31, 'replayed': 1, 'rejected': 2, 'unknown': 0}
```

The one replayed exam had a timeout on its first request, so the client sent it again with the same key and got the saved answer. It was still booked once.

|         | A   | B   | total |
| ------- | --- | --- | ----- |
| emails  | 26  | 4   | 30    |
| retries | 12  | 2   | 14    |

There are 30 emails with 30 different message ids, so nothing was sent twice. When B stopped it had just failed `207ff290` (ITSE4932-FIN), and A sent it later, so nothing was lost.

Dead-letter queues:

```
$ python peek_dead.py exam_notifications.dead
  1. reason=rejected  attempts=3  b'{"message_id": "b8290b5b79a74b7198de551b07431db4", ...   (ITSE3638-FIN)
  2. reason=rejected  attempts=3  b'{"message_id": "5dd67bca8fc34613b697535d0ce3e1d7", ...   (ITSE4777-MID)
  3. reason=rejected  attempts=1  b'{not json at all'
3 message(s) in exam_notifications.dead

$ python peek_dead.py timetable.dead
  1. reason=rejected  attempts=1  b'{not json at all'
1 message(s) in timetable.dead
```

Two events failed 3 times and were moved aside. The broken message was published to the exchange, so both queues got a copy and both sent it to their dead queue right away.

Timetable:

```
$ python check_timetable.py
booked exams: 32, rows in timetable: 32, days: 6
missing: 0 []
more than once: 0 []
```

Every exam is in the timetable exactly once, including the 2 that could not be emailed, because the timetable has its own queue.

## Log lines of a retried event

```
exams.log   {"time": "2026-12-25T15:08:16.346", "service": "exams", "message": "event published", "exam_id": "ITSE2207-MID", "message_id": "c1455f56dc53409e83d1cbd0becd43c8"}
timetable   15:08:16 [timetable] c1455f56 ITSE2207-MID done (attempt 1)
notifier A  15:08:16 [A] c1455f56 ITSE2207-MID attempt 1 failed (mail server not answering), retry in 0.5 s
notifier B  15:08:17 [B] c1455f56 ITSE2207-MID done (attempt 2)
outbox.log  15:08:17 B c1455f56dc53409e83d1cbd0becd43c8 to the 34 students of ITSE2207: ITSE2207-MID on 2027-01-15 slot 2 in A101
```

A failed and put the message back in the queue, then B took it and sent it on the second attempt.
