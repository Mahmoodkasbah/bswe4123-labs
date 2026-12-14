# Lab Assignment 5 - A Safe Client for the Exams Office

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

| File | Port | What it does |
|---|---|---|
| room_service.py | 8001 | Room Booking Service: the rooms and their bookings |
| exam_service.py | 8002 | Exam Scheduler Service: schedules an exam by booking a room |
| exams.py | - | the client for the exams office |
| make_exams.py | - | makes a csv file of exams |
| observability.py | - | from Lab 4 (request ids, JSON logs, one error format) |
| analyze_logs.py | - | p50/p95 from the logs, or all lines of one request id |
| exams.csv | - | the 34 exams of the batch |

To run (each service in its own terminal):
```
py -m pip install fastapi uvicorn httpx

# the two services
LOG_FILE=rooms.log py -m uvicorn room_service:app --port 8001
LOG_FILE=exams.log py -m uvicorn exam_service:app --port 8002

# the client
py exams.py rooms
py exams.py schedule BSWE4321-FIN 2027-01-10 1 B201 55
py exams.py show BSWE4321-FIN
py exams.py check

# the batch file (34 exams)
py make_exams.py 34 exams.csv
py exams.py schedule-batch exams.csv
```

To repeat the tests of part 3 and 4 (delete the old logs first, and restart both services before each test):
```
rm -f *.log

# slow room service, used in all tests below
LOG_FILE=rooms.log ROOMS_DELAY=0.2 py -m uvicorn room_service:app --port 8001

# test 1: stop half way -> start the batch, press Ctrl+C after about 16 exams, run it again, then check
py exams.py schedule-batch exams.csv
py exams.py schedule-batch exams.csv
py exams.py check

# test 2: the Exam Scheduler loses its first replies
LOG_FILE=exams.log LOSE_FIRST_REPLY=1 py -m uvicorn exam_service:app --port 8002
py exams.py schedule-batch exams.csv
py exams.py schedule-batch exams.csv
py exams.py check

# p50/p95 from the logs, and the trail of one request id
py analyze_logs.py client.log exams.log rooms.log
py analyze_logs.py client.log exams.log rooms.log --id <request id>
```
The commands use `py` (Windows); on Linux or Mac use `python`. In PowerShell set the variables first, for example `$env:LOG_FILE="rooms.log"; $env:ROOMS_DELAY="0.2"`.

---

## 1. The client

exams.py has these commands: `rooms`, `schedule`, `show`, `schedule-batch`, and `check`, which I added to count the bookings of each exam. Each result is printed on one line with the request id. For a 422 it prints all the problems, and if no answer comes it prints unknown.

```
$ py exams.py rooms
OK 200  rooms:   [request 3d4b4e52666a]
     A101  40 seats
     A102  40 seats
     B201  80 seats
     B202  80 seats
     C301  120 seats
     L001  200 seats

$ py exams.py schedule BSWE4321-FIN 2027-01-10 1 B201 55
OK 201  BSWE4321-FIN booked in B201 on 2027-01-10 slot 1   [request c762b7be6049]

$ py exams.py schedule bswe-1 2027-13-40 7 b2 0
X  422  The request is not valid   [request 80e7a120f7ea]
      exam_id: String should match pattern '^[A-Z]{4}\d{4}-(MID|FIN)$'
      date: Input should be a valid date or datetime, month value is outside expected range of 1-12
      slot: Input should be less than or equal to 4
      room: String should match pattern '^[A-Z]\d{3}$'
      students: Input should be greater than or equal to 1

$ py exams.py schedule BSWE4321-MID 2027-01-11 2 A101 65
X  422  Room A101 has 40 seats but the exam has 65 students   [request b6b0e65ff55f]

$ py exams.py show BSWE4321-FIN
OK 200  BSWE4321-FIN   [request f4a72a2062ab]
     room B201, 2027-01-10 slot 1, 55 students, booking #1

$ py exams.py schedule BSWE4321-FIN 2027-01-12 3 C301 55
X  409  Exam BSWE4321-FIN is already scheduled   [request d1c844bfe518]

$ py exams.py show COMP1111-MID
X  404  Exam COMP1111-MID is not scheduled   [request b95fc7ce1267]
```

To test unknown I stopped the Exam Scheduler. The client tried 3 times, didn't get any answer, and printed unknown instead of failed:
```
$ py exams.py schedule ITSE2100-FIN 2027-01-12 1 A102 30
?  unknown - no answer, the exam may or may not be booked   [request e75d16533d0e]
```

---

## 2. Idempotency-Key on POST /exams

The service makes a sha256 fingerprint of the body. If the key is already saved:
- same fingerprint -> it returns the saved answer with `Idempotent-Replayed: true` and doesn't book again
- different fingerprint -> 422

Only a successful answer is saved with the key.

The key is reserved at the start of the request (saved with no body yet). If a retry with the same key comes while the first request is still working (for example the room service is slow and the client timed out), the service does not book again: it answers `409 "A request with this Idempotency-Key is still in progress"` with `Retry-After: 1`. The client sees this, waits and asks again, and then gets the saved answer. If the request fails (409, 422, 5xx), the key is removed again, so only a successful answer stays saved.

I tested it with ROOMS_DELAY=1.5 (one exam takes about 3 s, but the client waits only 2 s):
```
client  WARNING attempt failed  {'attempt': 1, 'reason': 'timeout'}
exams   INFO    key in progress {'key': 'f0dc0da74cda4887958100ae4060bb6b'}
client  WARNING attempt failed  {'attempt': 2, 'reason': 'still in progress'}
exams   INFO    exam scheduled  {'exam_id': 'BSWE1234-FIN', 'room': 'B201', ...}
exams   INFO    idempotent replay
client  INFO    request         {'status': 201, 'attempts': 3, 'replayed': True, 'duration_ms': 3572.1}

$ py exams.py check
     1 bookings for 1 exams, exams booked twice: 0 []
```
Before this change the second attempt booked again at the room service, got 409 and the client printed "already scheduled", which was not true for the user.

I tested it with curl, using the same key 3 times:
```
POST /exams  key=test-key-123  slot 1  ->  201 Created  booking_id 2
POST /exams  key=test-key-123  slot 1  ->  201 Created  idempotent-replayed: true, booking_id 2 (same booking)
POST /exams  key=test-key-123  slot 2  ->  422 "This Idempotency-Key was already used for a different request"
```

In the client, `schedule` makes a new key (uuid4) for each operation. The function `call()` keeps the same key and the same X-Request-ID on every retry. GET is always retried, but POST is only retried when it has a key. Without a key we don't know if the first one was done, so sending it again could book twice.

---

## 3. Running the batch again

In schedule-batch the key is made from the exam id: `"exam-" + sha256(exam_id)`. So the same exam gets the same key every time I run the file.

I made 34 exams with `py make_exams.py 34 exams.csv`: 32 good ones, plus 2 wrong ones on purpose (65 students in A101 which has 40 seats, and the date 2027-02-30).

All the numbers in parts 3 and 4 come from my laptop (Windows, Python 3.13), with ROOMS_DELAY=0.2. Before each test I deleted the old logs and restarted both services.

**Stop half way and run again** (ROOMS_DELAY=0.2)

| Run | new | replayed | rejected | unknown |
|---|---|---|---|---|
| run 1 (stopped after 16 exams) | 16 | 0 | 0 | 0 |
| run 2 | 16 | 16 | 2 | 0 |

Run 1 was stopped in the middle (the client was killed, like Ctrl+C), so it did not print its counts; the 16 are the lines printed with `201 new`. The last one was `[16/34] COMP4552-FIN A102 -> 201 new`.

```
$ py exams.py check        (after run 2)
     32 bookings for 32 exams, exams booked twice: 0 []
```

In run 2 the first 16 exams were replayed: their keys were already saved, so they were not booked again. Exam 17 (ITSE3845-MID) was booked as new, because the client was stopped before its request reached the service. 16 + 16 = 32 and every exam has exactly one booking.

(In an earlier try on Linux the client was stopped while exam 17 was already being booked on the server, so run 2 showed 15 new and 17 replayed. Both cases are safe: if the first request was done, the key replays it; if not, it is booked now, once.)

**Exam Scheduler losing its first replies** (LOSE_FIRST_REPLY=1, new services)

| Run | new | replayed | rejected | unknown |
|---|---|---|---|---|
| first run | 0 | 32 | 2 | 0 |
| run again | 0 | 32 | 2 | 0 |

In the first run the exams were booked in that run, but every first reply was late, so the client timed out after 2 s. Then it sent the second attempt with the same key and got the saved answer. That's why they show as replayed and not new. In client.log all the answers came on attempt 2.

```
$ py exams.py check        (after both runs of this test)
     32 bookings for 32 exams, exams booked twice: 0 []
```

The services keep everything in memory and were restarted before each test, so I ran `check` at the end of each test. Both times every exam has exactly one booking.

**Trail of one exam whose first reply was lost** (COMP3432-FIN, first run with LOSE_FIRST_REPLY=1):
```
$ py analyze_logs.py client.log exams.log rooms.log --id <id>
22:40:31.823 rooms   INFO    request              {'method': 'GET', 'path': '/rooms/B201', 'status': 200, 'duration_ms': 210.9}
22:40:31.827 exams   INFO    called room service  {'method': 'GET', 'path': '/rooms/B201', 'status': 200}
22:40:32.048 rooms   INFO    room booked          {'booking_id': 1, 'exam_id': 'COMP3432-FIN', 'room': 'B201', 'date': '2027-01-12', 'slot': 4}
22:40:32.049 rooms   INFO    request              {'method': 'POST', 'path': '/bookings', 'status': 201, 'duration_ms': 218.9}
22:40:32.051 exams   INFO    called room service  {'method': 'POST', 'path': '/bookings', 'status': 201}
22:40:32.052 exams   INFO    exam scheduled       {'exam_id': 'COMP3432-FIN', 'room': 'B201', 'key': 'exam-24791de5ed2a861ddef9ab59'}
22:40:33.482 client  WARNING attempt failed       {'attempt': 1, 'reason': 'timeout'}
22:40:34.613 exams   INFO    idempotent replay    {'key': 'exam-24791de5ed2a861ddef9ab59'}
22:40:34.657 exams   INFO    request              {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 45.9}
22:40:34.661 client  INFO    request              {'method': 'POST', 'path': '/exams', 'status': 201, 'attempts': 2, 'replayed': True, 'duration_ms': 3991.8}
22:40:35.055 exams   INFO    request              {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 3519.2}
```
- The first attempt booked the room (booking 1) and the exam was scheduled at 32.052.
- The reply was held for 3 s, so the client gave up after 2 s (33.482, timeout).
- The client waited 0.5 s and sent attempt 2 with the same key and the same request id. The service found the key and returned the saved answer (45.9 ms). There is only one "room booked" line, so the room was not booked again.
- The last line is the first attempt's reply. It is written last, at 35.055 (3519 ms), because it was held back. The client was not waiting for it anymore.
- For the client this exam took 3991.8 ms: 2 s timeout + 0.5 s wait + opening a new connection twice.

---

## 4. Logs and times

The client writes client.log in the same JSON format as the services, so one exam can be followed through all 3 logs by its request id. This one worked on the first attempt (for one whose first reply was lost, see part 3):
```
$ py analyze_logs.py client.log exams.log rooms.log --id <id>
22:39:11.335 rooms   INFO    request              {'method': 'GET', 'path': '/rooms/B201', 'status': 200, 'duration_ms': 217.7}
22:39:11.337 exams   INFO    called room service  {'method': 'GET', 'path': '/rooms/B201', 'status': 200}
22:39:11.548 rooms   INFO    room booked          {'booking_id': 1, 'exam_id': 'COMP3432-FIN', 'room': 'B201', 'date': '2027-01-12', 'slot': 4}
22:39:11.549 rooms   INFO    request              {'method': 'POST', 'path': '/bookings', 'status': 201, 'duration_ms': 209.4}
22:39:11.552 exams   INFO    called room service  {'method': 'POST', 'path': '/bookings', 'status': 201}
22:39:11.553 exams   INFO    exam scheduled       {'exam_id': 'COMP3432-FIN', 'room': 'B201', 'key': 'exam-24791de5ed2a861ddef9ab59'}
22:39:11.554 exams   INFO    request              {'method': 'POST', 'path': '/exams', 'status': 201, 'duration_ms': 465.3}
22:39:11.601 client  INFO    request              {'method': 'POST', 'path': '/exams', 'status': 201, 'attempts': 1, 'replayed': False, 'duration_ms': 804.7}
```

Times of the batch: one clean run of all 34 exams on new services, with ROOMS_DELAY=0.2, no LOSE_FIRST_REPLY, and the old logs deleted first (only successful requests are counted). I did not take the times from the tests of part 3, because there the replayed exams are answered in a few ms and would mix with the new ones.

```
$ py analyze_logs.py client.log exams.log rooms.log
```

| Seen by | Request | count | p50 (ms) | p95 (ms) |
|---|---|---|---|---|
| client | POST /exams | 32 | 653.0 | 1115.7 |
| Exam Scheduler | POST /exams | 32 | 423.7 | 465.3 |
| Room Booking | GET /rooms/{id} | 33 | 208.0 | 214.5 |
| Room Booking | POST /bookings | 32 | 206.0 | 218.4 |

GET /rooms/{id} is 33 and not 32 because BSWE4999-FIN also read room A101 before it was rejected for having too many students.

- Room Booking takes about 207 ms. That's the 200 ms delay plus a little work.
- The Exam Scheduler takes about 424 ms, about two times the room service. For each exam it calls the room service two times, one after the other: first GET the room to check the seats, then POST the booking (208 + 206). The few ms left are its own work, like the key, the fingerprint and the logs.
- The client takes about 230 ms more than the scheduler at p50, and about 650 ms more at p95. The client uses `httpx.request`, which makes a new client and opens a new connection for every request, and on Windows this is slow. It also waits for the reply to come back and writes its log. The services can't see any of this time, because it happens before the request reaches them or after the reply leaves them.

The number that matters to the exams office is the client one, because that's what they really wait. When the replies were lost the difference was much bigger: the scheduler answered the retry in a few ms, but the client waited about 4 s for each exam (see the trail in part 3).

**Note about localhost on Windows:** at first the client used `http://localhost:8002`. On Windows the client took about 3100 ms for each exam while the scheduler took only about 430 ms, and two exams went over the 2 s timeout and were retried (they showed as replayed). The reason is that `localhost` first tries IPv6 (`::1`), but uvicorn listens only on IPv4, so every connection waited about 2 s before it fell back to `127.0.0.1`. I changed the URLs to `http://127.0.0.1:...` in exams.py and exam_service.py. Even then no exam was booked twice, because the retries used the same key.
