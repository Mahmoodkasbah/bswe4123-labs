# Lab 3 – Two Services Talking over HTTP


**Name:** محمود كسبة  
**Student ID:** 120220219  
**Instructor:** Esraa Ferwana  
| Service | Port | Role |
|---|---|---|
| Courses Service | 8001 | Knows every course and its capacity (from Lab 2, with an optional delay). |
| Enrollment Service | 8002 | Enrolls students. It is a server to its clients and a client of the Courses Service. |

---

## Read the code

1. **Where does the service get the address of the Courses Service?**
   From the environment variable `COURSES_URL`, read with `os.getenv`. If the variable is not set, it uses the default `http://localhost:8001`.
2. **Which line makes the Enrollment Service a client of another service?**
   `reply = courses_api.get(f"/courses/{code}")` in `fetch_course`. It sends an HTTP request to the Courses Service. (`courses_api = httpx.Client(...)` creates the client.)
3. **What does `fetch_course` return when the Courses Service is down or too slow?**
   It does not crash. If the service is down (`ConnectError`), it raises `503 Service Unavailable`. If it is too slow (`TimeoutException`), it raises `504 Gateway Timeout`. FastAPI sends these to the caller as clear error answers.
4. **Why create `courses_api` once, at the top?**
   One client is reused for every request, so it can keep its connections open (connection pooling) instead of opening a new TCP connection each time. It is faster and wastes fewer resources, and the settings (URL, timeout) are set in one place.

---

## Experiment 1 · Two services working together

Course `BSWE4321` has capacity 30, and course `BSWE4123` has capacity 1.

| Step | Request | Status |
|---|---|---|
| 1 | Create `BSWE4321` (capacity 30) | 201 Created |
| 1 | Create `BSWE4123` (capacity 1) | 201 Created |
| 2 | Student 120201111 → BSWE4321 | 201 Created |
| 2 | Student 120201111 → BSWE4123 | 201 Created |
| 2 | Student 120202222 → BSWE4321 | 201 Created |
| 2 | Student 120202222 → BSWE4123 | **409 Conflict – "The course is full"** |
| 3 | Student 120201111 → XXX9999 (does not exist) | 404 Not Found |
| 4 | GET schedule of 120201111 | 200 OK (2 courses) |

**Which request was rejected because the course was full?** The second student's enrollment in `BSWE4123`, because its capacity is 1 and the first student already took the seat.

**Terminal of the Courses Service (step 5):** every enrollment and the schedule show up as `GET /courses/{code}` calls:

```
"POST /courses HTTP/1.1" 201 Created
"POST /courses HTTP/1.1" 201 Created
"GET /courses/BSWE4321 HTTP/1.1" 200 OK
"GET /courses/BSWE4123 HTTP/1.1" 200 OK
"GET /courses/BSWE4321 HTTP/1.1" 200 OK
"GET /courses/BSWE4123 HTTP/1.1" 200 OK
"GET /courses/XXX9999 HTTP/1.1" 404 Not Found
"GET /courses/BSWE4123 HTTP/1.1" 200 OK      <- schedule
"GET /courses/BSWE4321 HTTP/1.1" 200 OK      <- schedule
```

**Every HTTP request in one enrollment:**
1. Browser → Enrollment Service: `POST /enrollments` with `{student_id, course_code}`.
2. Enrollment Service → Courses Service: `GET /courses/{course_code}`.
3. Courses Service → Enrollment Service: `200 OK` with the course (and its capacity).
4. The Enrollment Service checks the capacity and the duplicates, and saves the enrollment.
5. Enrollment Service → Browser: `201 Created` with the student and the course.

This is the three-tier idea: the Enrollment Service is a server for the browser and a client of the Courses Service.

---

## Experiment 2 · Configuration and an unavailable service

| Step | What I did | Answer |
|---|---|---|
| 1 | `GET /config` | `{"courses_url": "http://localhost:8001", "timeout_seconds": 2.0}` |
| 2 | Restarted with `COURSES_URL=http://localhost:9999`, then `GET /config` | `{"courses_url": "http://localhost:9999", ...}` |
| 3 | Enroll with the wrong address | **503** – "The Courses Service is unavailable" |
| 4 | Correct address, Courses Service stopped, enroll | **503** – "The Courses Service is unavailable" |

**Was the Enrollment Service still running?** Yes. After the 503, `GET /config` still answered `200 OK`. Only the requests that needed the Courses Service failed. This is a partial failure.

**Why is 503 better than a crash or a 500?**
- A crash would stop the whole Enrollment Service, so even the requests that don't need the Courses Service would fail.
- A 500 means "a bug in this server", so the client cannot tell what went wrong.
- A 503 says clearly: "I am fine, but a service I depend on is unavailable, try again later." The client can show a helpful message or retry.

---

## Experiment 3 · A slow service, and threads to the rescue

`COURSES_DELAY=0.5`, with 5 courses in the schedule.

| Version of the schedule | COURSES_DELAY | Time measured (s) | Time expected (s) |
|---|---|---|---|
| One call after another | 0.5 | **2.52** | 5 × 0.5 = 2.5 |
| Parallel (threads) | 0.5 | **0.51** | ≈ 0.5 |

**Explain the two times.** In the first version, the 5 calls run one after another, and each waits 0.5 s, so the total is about 5 × 0.5 = 2.5 s. With a `ThreadPoolExecutor`, the 5 calls are sent at the same time on 5 threads, so they all wait together and the total is about one delay, 0.5 s: five times faster.

**Why did the threads help so much here?** The calls spend almost all their time **waiting** for the network and the slow service, not using the CPU. While one thread waits, the others can send their requests, so the waiting times overlap. (And the Courses Service uses `await asyncio.sleep`, so it can serve the 5 requests at once.)

**Would threads help the same way if each call was computing instead of waiting?** No. CPU work needs the processor all the time, so the threads would have to share it. In Python, the GIL also lets only one thread run Python code at a time. So the total time would stay about the same. Threads hide waiting (I/O-bound work), not computing (CPU-bound work). For CPU-bound work we would need several processes.

---

## Experiment 4 · How long should a client wait?

`COURSES_DELAY=3`: the Courses Service takes 3 s to answer.

| Step | COURSES_TIMEOUT | Status | Waiting time |
|---|---|---|---|
| 2 | 1 s | **504** – "The Courses Service did not answer in time" | ≈ 1.0 s |
| 3 | 5 s | **201 Created** | ≈ 3.0 s |

**Which timeout is better, and when?**
- **A student on registration day → a short timeout (1 s).** A person is waiting, and thousands of requests arrive at once. It is better to fail fast with a clear 504 and let the student retry than to keep them waiting, while requests pile up and hold the server's threads.
- **A night job that prints transcripts → a long timeout (5 s or more).** Nobody is waiting, and what matters is that the job finishes. Waiting longer avoids failing on a service that is only slow.

**The trade-off:** a short timeout gives fast answers and protects the server, but it may give up on a service that is only slow, not dead. A long timeout succeeds more often, but the client waits longer and resources stay busy. The client cannot tell a slow service from a dead one, so the timeout is a guess chosen for each situation.

---

## Challenge · Keep the schedule useful when a service fails

**The change.** The schedule now uses `fetch_course_or_placeholder`. If `fetch_course` fails with 503 or 504, it returns `{"code": ..., "available": false}` instead of failing the whole request. The answer has a `partial` field that is `true` when at least one course is missing its details. Other errors (like 404) are still raised.

```python
@app.get("/students/{student_id}/schedule")
def schedule(student_id: str):
    codes = sorted(enrollments.get(student_id, set()))
    with ThreadPoolExecutor(max_workers=10) as pool:
        courses = list(pool.map(fetch_course_or_placeholder, codes))
    partial = any(course.get("available") is False for course in courses)
    return {"student_id": student_id, "partial": partial, "courses": courses}


def fetch_course_or_placeholder(code: str) -> dict:
    try:
        return fetch_course(code)
    except HTTPException as error:
        if error.status_code in (503, 504):
            return {"code": code, "available": False}
        raise
```

**Test: both services running**

```json
{"student_id": "120201234", "partial": false,
 "courses": [{"code": "BSWE4123", "title": "Course BSWE4123", "credits": 3, "capacity": 30},
             {"code": "BSWE4321", "title": "Course BSWE4321", "credits": 3, "capacity": 30}]}
```

**Test: Courses Service stopped after enrolling** (before the change, this was a 503 error):

```json
{"student_id": "120201234", "partial": true,
 "courses": [{"code": "BSWE4123", "available": false},
             {"code": "BSWE4321", "available": false}]}
```

The student still sees which courses they are enrolled in, and `partial: true` tells the client that some details are missing. This hides part of the failure from the user (failure transparency) instead of turning a partial failure into a total one.
