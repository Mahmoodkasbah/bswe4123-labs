# Lab Assignment 3 - Exam Scheduler Service

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

The Exam Scheduler books a room for an exam by calling my Room Booking Service from Lab Assignment 2. It picks the smallest free room that fits the students.

- `booking_service.py` - Room Booking Service, port 8000
- `exam_scheduler.py` - Exam Scheduler, port 8003
- `test_scheduler.py` - creates rooms and sends test exams

To run, start each service in its own terminal, then run the tests:

```
uvicorn booking_service:app --port 8000
uvicorn exam_scheduler:app --port 8003
python test_scheduler.py
```

## Task 1 - The service

`POST /exams` takes an exam (exam_id, course_code, day, start_hour, end_hour, students) and does this:

1. It uses `exam-{exam_id}` as the booking id.
2. It checks `GET /bookings/exam-{exam_id}`. If the exam is already booked, it returns that room (200).
3. It gets the rooms, keeps the ones that are big enough, and sorts them from smallest to largest.
4. It tries `PUT /bookings/...` on each room. If a room answers 409 (busy), it tries the next one.
5. If no room works, it returns 409.

It returns 201 when it books a room, 409 when there is no free room, and 503 when the booking service can't be reached.

My test output (rooms: A101=40, B205=30, C301=60, HALL1=150):

```
E1: 35 students, 9-11      -> 201  A101
E2: 35 students, 9-11      -> 201  C301   (A101 is busy)
E3: 25 students, 9-11      -> 201  B205
E4: 35 students, 10-12     -> 201  HALL1
E5: 35 students, 9-11      -> 409  no free room
E6: 500 students           -> 409  no room big enough
E1 sent again              -> 200  A101 (not booked twice)
```

## Task 2 - Settings

All settings come from environment variables:

| Variable        | Default               |
| --------------- | --------------------- |
| BOOKING_URL     | http://localhost:8000 |
| BOOKING_TIMEOUT | 2.0                   |
| MAX_RETRIES     | 3                     |
| BACKOFF_SECONDS | 0.5                   |

`GET /config` shows them:

```
{"booking_url":"http://localhost:8000","timeout_seconds":2.0,"max_retries":3,"backoff_seconds":0.5}
```

## Task 3 - Retries

Every call to the booking service goes through one function, `call_booking`. It retries on a timeout, a connection error or a 5xx answer, and waits 0.5 s, then 1 s, then 2 s. It never retries a 404 or a 409, because those are real answers: the room doesn't exist or it's busy, so sending the request again would give the same answer. If all the tries fail, it returns 503.

**Booking service stopped:** I got 503 after about 3.5 s.

```
GET /bookings/exam-E7 failed (connection error), retry 1/3 in 0.5 s
GET /bookings/exam-E7 failed (connection error), retry 2/3 in 1.0 s
GET /bookings/exam-E7 failed (connection error), retry 3/3 in 2.0 s
POST /exams 503
```

**Restart during retries:** I set `MAX_RETRIES=5`, stopped the booking service, sent exam E8, and started the service again while the scheduler was retrying. The request succeeded with 201 (room A101), and the office never saw the error. When I sent E8 again, I got 200 with the same room, and there was still only one booking.

My Lab 2 service kept its data only in memory, so restarting it deleted the rooms. To fix this, I made it save the data to `booking_data.json` and load it again when it starts.

**Why it is safe to retry:** the booking uses PUT with an id that comes from the exam id, not POST. If the reply is lost and the scheduler sends the request again, it is the same id with the same data, so the booking service answers 200 and doesn't create a second booking. The scheduler also checks whether the exam is already booked before it starts. So the same exam can't end up booked twice.

## Task 4 - Delay and timeout

I added `BOOKING_DELAY` to the booking service (with `asyncio.sleep`, like in Lab 3). A successful request makes 3 calls to the booking service.

| Delay | Timeout | Status | Time   |
| ----- | ------- | ------ | ------ |
| 0.5 s | 2 s     | 201    | 1.55 s |
| 1.5 s | 1 s     | 503    | 7.54 s |
| 1.5 s | 3 s     | 201    | 4.55 s |

- **Run 1:** each call is faster than the timeout, so it takes about 3 × 0.5 s.
- **Run 2:** each call needs 1.5 s, but the scheduler waits only 1 s, so every try times out. That's 4 tries × 1 s plus 3.5 s of waiting between them, about 7.5 s, and then 503. The retries didn't help, because the service was slow, not down.
- **Run 3:** the timeout is longer than the delay, so every call works the first time: about 3 × 1.5 s.

**Trade-off:** a short timeout gives a fast answer when the service is down. But if the service is just slow, every try fails, and the user waits even longer for nothing. A long timeout lets a slow service finish, but if the service is really down, the user waits a long time before getting an error. More retries help with short problems like a restart, but they make the worst case slower. For the exams office, I think a timeout of 2-3 s with 3 retries is reasonable.
