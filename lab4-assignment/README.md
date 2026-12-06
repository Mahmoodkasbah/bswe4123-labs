# Lab Assignment 4 - Making the Exam Scheduler Observable

**Name:** محمود كسبة  
**Student ID:** 120220219  
**Instructor:** Esraa Ferwana  

## Overview

In this lab, I updated the **Exam Scheduler Service** and the **Room Booking Service** from Lab Assignment 3 to make failures easy to diagnose and trace across both services. I reused `observability.py` from Lab 4 so both services share the same request ID propagation, structured JSON logging, and unified error response format.

### Project Files

- `observability.py` — Shared middleware and helpers for `X-Request-ID` tracking, JSON logging, and consistent error responses.
- `booking_service.py` — Room Booking Service running on port `8000` (supports simulated delay via `BOOKING_DELAY` and simulated failures via `BOOKING_FAIL_RATE`).
- `exam_scheduler.py` — Exam Scheduler Service running on port `8003` (handles input validation, room selection, retries with exponential backoff, and status code mapping).
- `test_situations.py` — Script to test different HTTP status code scenarios against `POST /exams`.
- `load_test.py` — Script that sends 50 exam requests to evaluate retry behavior and latency under failures.
- `analyze_logs.py` — Log analysis script that reads `scheduler.log` and `booking.log` to compute recovery counts, `p50`/`p95` latencies, and reconstruct a full request trail.

---

## How to Run

Start each service in its own PowerShell terminal with `LOG_FILE` enabled so JSON logs are saved to disk as well as printed to the console:

```powershell
# Terminal 1: Room Booking Service
$env:LOG_FILE="booking.log"
uvicorn booking_service:app --port 8000 --no-access-log

# Terminal 2: Exam Scheduler Service
$env:LOG_FILE="scheduler.log"
$env:BOOKING_URL="http://127.0.0.1:8000"
uvicorn exam_scheduler:app --port 8003 --no-access-log
```

On Windows, I use `127.0.0.1` instead of `localhost`. With `localhost`, Windows tries IPv6 first and waits about 2 s on every new connection.

To run the functional test cases:
```powershell
python test_situations.py
```

To run the 50-request failure test (Task 4), first run `python test_situations.py` once to create the rooms. Then stop both services and delete the old logs with `Remove-Item *.log`.
```powershell
# In Terminal 1 (restart booking service with 30% failure rate)
$env:LOG_FILE="booking.log"
$env:BOOKING_FAIL_RATE="0.3"
uvicorn booking_service:app --port 8000 --no-access-log

# In Terminal 3
python load_test.py 50
python analyze_logs.py scheduler.log booking.log
```

---

## Task 1 - Input Validation

Both services validate incoming payloads with Pydantic before executing any business logic:

- **`exam_id`**: Must follow the pattern `^EX\d{4}$` (e.g., `EX1001`).
- **`course_code`**: Must follow the pattern `^[A-Z]{4}\d{4}$` (e.g., `BSWE4321`).
- **`room_id`** (in Room Booking Service): Must follow `^[A-Z]{1,5}\d{1,4}$` (e.g., `A101`, `HALL1`).
- **`start_hour` & `end_hour`**: Both must be integers between `8` and `20`, and `end_hour` must be strictly greater than `start_hour`.
- **`students`**: Must be between `1` and `500`.
- **`day`**: Must not be in the past (`day >= date.today()`).

### Why `field_validator` instead of `model_validator`?
I implemented the `end_hour > start_hour` check as a `@field_validator("end_hour")` rather than a `@model_validator`. In Pydantic v2, a `model_validator(mode="after")` is skipped if any individual field fails validation, which would force the user to fix errors one by one. Using `field_validator` ensures all validation checks run in the same pass and every error is returned together in a single `422` response.

### Example `422` Response (Multiple Validation Errors)

```json
{
  "error": {
    "status": 422,
    "message": "The request is not valid",
    "request_id": "737fddab46be",
    "details": [
      {
        "field": "exam_id",
        "problem": "String should match pattern '^EX\\d{4}$'"
      },
      {
        "field": "course_code",
        "problem": "String should match pattern '^[A-Z]{4}\\d{4}$'"
      },
      {
        "field": "day",
        "problem": "Value error, day must not be in the past"
      },
      {
        "field": "end_hour",
        "problem": "Value error, end_hour must be after start_hour"
      },
      {
        "field": "students",
        "problem": "Input should be greater than or equal to 1"
      }
    ]
  }
}
```

The Room Booking Service behaves the exact same way, returning all field validation issues in `error.details`.

---

## Task 2 - Unified Error Format, Request IDs, and JSON Logs

### 1. Unified Error Format
All error responses across both services (`404`, `409`, `422`, and `5xx`) are generated via `error_body()` in `observability.py` so clients always receive a predictable JSON structure containing the `request_id`:

```json
{
  "error": {
    "status": 404,
    "message": "Room Z999 not found",
    "request_id": "7831dc442ddd"
  }
}
```

### 2. Request ID Propagation
The HTTP middleware in `observability.py` reads `X-Request-ID` from incoming headers (or creates a new 12-character hex ID if missing), stores it in a `ContextVar`, and attaches it to the outgoing response header. Inside `exam_scheduler.py`, `call_booking()` explicitly forwards `X-Request-ID: request_id()` on every outbound request to the Room Booking Service and keeps that exact same ID across all retries.

### 3. Structured JSON Logging
Every HTTP request in both services emits a single JSON log line with `time`, `level`, `service`, `request_id`, `message`, `method`, `path`, `status`, and `duration_ms`. In addition, the Exam Scheduler logs:
- `called room booking service` (with attempt number, status, and latency),
- `retrying call` (with attempt number, failure reason, and `wait_s` backoff duration),
- `gave up` (when all retry attempts are exhausted).

Example retry log line from `scheduler.log`:
```json
{
  "time": "2026-12-05T17:54:45.900",
  "level": "WARNING",
  "service": "scheduler",
  "request_id": "ca4507b3a82d",
  "message": "retrying call",
  "method": "GET",
  "path": "/bookings/exam-ex1669",
  "attempt": 3,
  "reason": "answer 500",
  "wait_s": 2.0
}
```

---

## Task 3 - Status Codes and Tested Situations

The Exam Scheduler maps outcomes and downstream failures to clear HTTP status codes so the exams office knows how to react:

- **`201 Created`**: Exam successfully scheduled in the smallest suitable available room.
- **`200 OK`**: Duplicate exam request; returns the existing booking (`already_booked: true`).
- **`409 Conflict`**: No room has enough capacity or all suitable rooms are already booked at that time.
- **`422 Unprocessable Entity`**: Invalid request fields (returned immediately without calling the booking service).
- **`502 Bad Gateway`**: The Room Booking Service kept returning `5xx` errors after all retries, or returned an unexpected `4xx` status.
- **`503 Service Unavailable`**: The Room Booking Service could not be reached (connection error or connection timeout) after all retries.
- **`504 Gateway Timeout`**: Calls to the Room Booking Service timed out after all retries.

| # | Situation Tested | Status Code | Observed Time | What the Exams Office Should Do Next |
|---|---|---|---|---|
| 1 | Valid exam request with an available room | **201** | 4.16 s* | Nothing; the assigned room is confirmed in the response. |
| 2 | Same valid exam submitted a second time | **200** | 0.01 s | Nothing; the existing booking is returned (`already_booked: true`). |
| 3 | Valid exam for 200 students (larger than all rooms) | **409** | 0.02 s | Choose a different time slot or split the exam into smaller groups; retrying the same request will not succeed. |
| 4 | Bad input (`E1`, `bswe`, `end_hour < start_hour`, `0` students, past `day`) | **422** | 0.01 s | Fix all fields listed in `error.details` and submit the request again. |
| 5 | Room Booking Service stopped / unreachable | **503** | 13.64 s | Wait a short while and try again; notify IT support if the outage persists. |
| 6 | Room Booking Service delayed (`BOOKING_DELAY=3`) with `BOOKING_TIMEOUT=1` | **504** | 9.67 s | Try again later; the booking service is running but responding too slowly. |
| 7 | Room Booking Service failing every call (`BOOKING_FAIL_RATE=1.0`) | **502** | 5.69 s | Try again later and report the `request_id` to IT support so they can inspect the logs. |

\* The first request took 4.16 s because my test script uses `localhost`, and on Windows the first connection to `localhost` waits about 2 s before it falls back to IPv4. The other cases also include about 2 s of this delay. For case 5, each try waited about 2 s to connect (4 tries × 2 s + 3.5 s backoff + 2 s). For case 6, 4 tries × 1 s + 3.5 s + 2 s. For case 7, 3.5 s of backoff + 2 s.

### A problem I found in the logs: a stopped service looked like a timeout

When I first stopped the Room Booking Service, the scheduler answered **504 "too slow"**, not 503:
```
status: 504 | time: 13.61s | "The Room Booking Service is too slow (timeout, 4 tries)"
```
On Windows, a refused connection is retried by the operating system for about 2 s. That is longer than my 2 s timeout, so httpx raised a `ConnectTimeout`, which is a kind of `TimeoutException`, and my code treated it as "too slow". This was wrong: the service was not slow, it was down.

I fixed it by catching `httpx.ConnectTimeout` **before** `TimeoutException`. A `ConnectTimeout` means the scheduler could not even connect (503). A read timeout means it connected but got no answer in time (504):
```python
except httpx.ConnectTimeout:            # could not even connect
    reason, status = "connection timeout", 503
except httpx.TimeoutException:          # connected, but no answer in time
    reason, status = "timeout", 504
```
After the fix, the same test gave the right code:
```
status: 503 | time: 13.64s | "The Room Booking Service cannot be reached (connection timeout, 4 tries)"
```

---

## Task 4 - Experiment with 0.3 Failure Rate and 50 Exam Requests

### Summary Metrics

I started the Room Booking Service with `BOOKING_FAIL_RATE=0.3` (causing 30% of incoming calls to fail with an unhandled `RuntimeError` / `500` error), then sent 50 exam requests using `python load_test.py` and ran `python analyze_logs.py`:

```text
POST /exams requests:             50
Succeeded:                        46
Succeeded only after a retry:     30
Succeeded at the first try:       16
Failed:                           4  [502]
Retries in total:                 70
p50 of POST /exams:               523.2 ms
p95 of POST /exams:               3529.4 ms
```

### Key Observations

- **Recovery with retries:** 30 of the 46 successful exams worked only because of retries. Each new exam needs 3 calls to the booking service (`GET /bookings/{id}`, `GET /rooms` and `PUT /bookings/{id}`), so many requests hit at least one `500`. Without retries, all 30 of them would have failed.
- **4 exams failed with 502:** in each of them, one call failed 4 times in a row (1 try + 3 retries). The scheduler gave up and answered 502, because the booking service was reachable but kept answering with errors.
- **p50 and p95:** without failures, `POST /exams` takes only a few milliseconds. The p50 of **523.2 ms** is a request that waited for one retry (0.5 s). The p95 of **3529.4 ms** is a request that needed 3 retries on one call (0.5 + 1 + 2 = 3.5 s of waiting). Almost all of the time is spent waiting between retries.

### Full Trail of One Recovered Request (`ca93f298bdfc`)

This is the trail of exam `EX1013` (`request_id: ca93f298bdfc`) across both services, in time order:

```text
18:11:00.262  booking   ERROR   unhandled error              RuntimeError: simulated bug in the Room Booking Service
18:11:00.263  scheduler INFO    called room booking service  GET /bookings/exam-ex1013  attempt 1  500
18:11:00.263  scheduler WARNING retrying call                GET /bookings/exam-ex1013  attempt 1  "answer 500"  wait 0.5 s
18:11:00.263  booking   INFO    request                      GET /bookings/exam-ex1013  500
18:11:00.767  booking   INFO    request                      GET /bookings/exam-ex1013  404
18:11:00.768  scheduler INFO    called room booking service  GET /bookings/exam-ex1013  attempt 2  404
18:11:00.769  booking   ERROR   unhandled error              RuntimeError: simulated bug in the Room Booking Service
18:11:00.770  booking   INFO    request                      GET /rooms  500
18:11:00.771  scheduler INFO    called room booking service  GET /rooms  attempt 1  500
18:11:00.771  scheduler WARNING retrying call                GET /rooms  attempt 1  "answer 500"  wait 0.5 s
18:11:01.274  booking   INFO    request                      GET /rooms  200
18:11:01.276  scheduler INFO    called room booking service  GET /rooms  attempt 2  200
18:11:01.278  booking   INFO    booking created              exam-ex1013 -> A101
18:11:01.279  booking   INFO    request                      PUT /bookings/exam-ex1013  201
18:11:01.280  scheduler INFO    called room booking service  PUT /bookings/exam-ex1013  attempt 1  201
18:11:01.280  scheduler INFO    exam booked                  EX1013 -> A101
18:11:01.280  scheduler INFO    request                      POST /exams  201  1019.3 ms
```

### How `request_id` Helped

Without a shared `request_id`, `booking.log` and `scheduler.log` would hold hundreds of mixed lines from 50 requests, and I couldn't tell which booking error caused which retry. When I filtered both files by `ca93f298bdfc`, I could see the whole story:
1. The first `GET /bookings/exam-ex1013` failed in the booking service with a `RuntimeError` (500), so the scheduler waited 0.5 s and tried again.
2. The second try returned `404`. That is expected: it means `EX1013` was not booked yet.
3. `GET /rooms` failed on the first try (500), waited 0.5 s, and worked on the second try (200).
4. `PUT /bookings/exam-ex1013` worked on the first try (201) and booked room `A101`. The whole request took 1019.3 ms, which is mostly the two 0.5 s waits.
