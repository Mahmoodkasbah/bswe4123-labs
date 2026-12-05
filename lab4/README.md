# Lab 4 – Validation, Error Handling and Logging

**Name:** محمود كسبة  
**Student ID:** 120220219  
**Instructor:** Esraa Ferwana  

| Service | Port | Role |
|---|---|---|
| Courses Service | 8001 | Validates course inputs, manages courses, and logs structured JSON events with request IDs. |
| Enrollment Service | 8002 | Validates enrollment requests, propagates `X-Request-ID` to the Courses Service, and handles upstream failures clearly. |

---

## Read the code

1. **Why does the middleware reuse the `X-Request-ID` it receives instead of always making a new id?**
   So that a single request can be traced across multiple services. When the Enrollment Service calls the Courses Service, it sends the same `X-Request-ID` in the header. If the Courses Service generated a new ID every time, the logs of the two services would have different IDs and could not be linked together.

2. **Why is the request id kept in a `ContextVar` and not in a normal global variable? (Think of 50 requests served at the same time.)**
   A normal global variable is shared across the whole process, so if 50 requests arrive concurrently, they would overwrite each other's IDs and corrupt the logs. `ContextVar` isolates the value per execution context (each async task/request), ensuring each request keeps its own ID safely.

3. **For an unexpected crash, the client receives only `"Internal server error"`, while the log keeps the details. Why?**
   Exposing internal stack traces, file paths, or error messages to the client is a security risk and confuses the caller. Keeping the full exception details in the server logs allows developers to debug the crash internally without leaking sensitive system internals.

4. **What do a 404, a 409 and a 422 answer have in common now?**
   They all return the exact same JSON structure: `{"error": {"status": ..., "message": ..., "request_id": ...}}` (with an optional `details` list for 422), and they all represent client/state errors where the client should not blindly retry without changing something.

---

## Experiment 1 · Validation and one error format

| Case | Status | Message (or field and problem) | Client's fault? |
|---|---|---|---|
| create a valid course | 201 | Course `BSWE4321` created (`201 Created`) | No (valid request) |
| lower-case course code | 422 | `code`: String should match pattern `^[A-Z]{4}\d{4}$` | Yes |
| three problems at once | 422 | `title` (at least 3 chars), `credits` ($\le 4$), `capacity` (Field required) | Yes |
| course that does not exist | 404 | `Course BSWE9999 not found` | Yes |
| route that does not exist | 404 | `Not Found` | Yes |
| student id too short | 422 | `student_id`: String should match pattern `^\d{9}$` | Yes |
| valid enrollment | 201 | Student `120201234` enrolled in `BSWE4321` | No (valid request) |
| course is now full | 409 | `The course is full` | No (valid request, course capacity reached) |

**How many problems did the service report for "three problems at once"? Why is it better to report all of them in one answer?**
It reported all **3** problems at once inside the `details` array. Reporting every validation error in a single response lets the client fix all invalid fields in one go, rather than fixing one field, retrying, and discovering the next error one request at a time.

**Open `http://localhost:8001/docs` and look at the `Course` schema. Where do the rules you added appear? Who benefits from that?**
The constraints (`pattern`, `minLength`, `maxLength`, `minimum`, `maximum`) appear directly inside the `Course` schema definition in the Swagger UI. Frontend developers and API consumers benefit from this because the documentation automatically reflects the exact contract without reading the backend source code.

**Find the line for one 422 in the terminal of the Courses Service. Which fields does it have?**
It has two log lines for that request:
1. A warning line with: `time`, `level` (`"WARNING"`), `service` (`"courses"`), `request_id`, `message` (`"invalid request"`), and `problems` (`3`).
2. The request summary line with: `time`, `level` (`"INFO"`), `service`, `request_id`, `message` (`"request"`), `method` (`"POST"`), `path` (`"/courses"`), `status` (`422`), and `duration_ms`.

---

## Experiment 2 · Follow one request across two services

**Log lines of my traced request (`lab4-mahmood-1`):**

```json
{"time": "2026-12-05T13:10:12.411", "level": "INFO", "service": "courses", "request_id": "lab4-mahmood-1", "message": "request", "method": "GET", "path": "/courses/BSWE4321", "status": 200, "duration_ms": 0.8}
{"time": "2026-12-05T13:10:12.414", "level": "INFO", "service": "enrollment", "request_id": "lab4-mahmood-1", "message": "called courses service", "code": "BSWE4321", "status": 200, "duration_ms": 4.2}
{"time": "2026-12-05T13:10:12.415", "level": "INFO", "service": "enrollment", "request_id": "lab4-mahmood-1", "message": "request", "method": "POST", "path": "/enrollments", "status": 201, "duration_ms": 5.4}
```

**Path of the request:**
`Client` $\xrightarrow{\text{POST /enrollments}}$ `Enrollment Service` $\xrightarrow{\text{GET /courses/BSWE4321 (200, 0.8 ms)}}$ `Courses Service` $\xrightarrow{\text{200 OK}}$ `Enrollment Service` $\xrightarrow{\text{201 Created (5.4 ms)}}$ `Client`

**Compare `duration_ms` of the request in the Enrollment Service with the one in the Courses Service. What is the rest of the time spent on?**
The `duration_ms` in the Enrollment Service ($5.4\text{ ms}$) is larger than in the Courses Service ($0.8\text{ ms}$) because it includes the entire round-trip: sending the internal HTTP request over localhost, serializing/deserializing JSON, network overhead between the two processes, and checking capacity/duplicate enrollment logic in memory.

**Without the request id, how would you find the matching lines if 200 students enrolled in the same second?**
It would be nearly impossible to match them reliably. Timestamps alone would show 200 overlapping requests in the same second, and `GET /courses/{code}` in the Courses Service does not even contain the `student_id`. Without `request_id`, you could not tell which course lookup belonged to which student's enrollment.

---

## Experiment 3 · Logs as data: p50 and p95

`COURSES_DELAY=0.2` with 100 random enrollment requests:

| Service and request | Count | p50 (ms) | p95 (ms) |
|---|---|---|---|
| `courses` `GET /courses/{id}` | 100 | 202.3 | 206.8 |
| `enrollment` `POST /enrollments` | 100 | 206.9 | 212.4 |

**What do p50 and p95 mean? Why do engineers look at p95 and not only at the average?**
- **p50 (median):** 50% of requests finished faster than this time, and 50% took longer. It represents the typical user experience.
- **p95:** 95% of requests finished faster than this time, while the slowest 5% took this long or longer.  
  Engineers look at **p95** because averages hide outliers—a small group of users could be experiencing terrible latency spikes while the overall average still looks healthy.

**Why is the time of `POST /enrollments` always a little larger than the time of `GET /courses/{id}`?**
Because `POST /enrollments` synchronously waits for `GET /courses/{id}` to complete, plus the extra overhead of the internal HTTP call, JSON parsing, and enrollment validation/storage logic inside the Enrollment Service.

**How many requests ended with 404? Are they a problem of the service or of the clients?**
**17** requests ended with `404` (those that randomly selected the non-existent course `"BSWE9999"`). They are a **client** problem—the clients requested a course code that does not exist, and both services behaved correctly by returning `404 Not Found`.

---

## Experiment 4 · Diagnose a failure from the logs

With `COURSES_FAIL_RATE=0.2` (before the challenge):

**Lines of a failed request (`python analyze_logs.py courses.log enrollment.log --id 8a4c19e2f01b`):**

```text
2026-12-05T13:14:05.102 courses    ERROR   unhandled error              {'error': 'RuntimeError: simulated bug in the Courses Service'}
2026-12-05T13:14:05.104 courses    INFO    request                      {'method': 'GET', 'path': '/courses/BSWE4321', 'status': 500, 'duration_ms': 1.5}
2026-12-05T13:14:05.107 enrollment INFO    called courses service       {'code': 'BSWE4321', 'status': 500, 'duration_ms': 4.8}
2026-12-05T13:14:05.108 enrollment ERROR   unhandled error              {'error': "HTTPStatusError: Server error '500 Internal Server Error' for url 'http://localhost:8001/courses/BSWE4321'"}
2026-12-05T13:14:05.109 enrollment INFO    request                      {'method': 'POST', 'path': '/enrollments', 'status': 500, 'duration_ms': 6.3}
```

**Where did the failure start, and what did the Enrollment Service answer its client?**
The failure started inside the **Courses Service** (`RuntimeError: simulated bug in the Courses Service`), which logged an `"unhandled error"` and returned `500 Internal Server Error`. In the Enrollment Service, `reply.raise_for_status()` raised an unhandled `HTTPStatusError`, causing the Enrollment Service to also crash on that request and return `500 Internal Server Error` to the client.

**Is that answer honest? Which status code from the table on page 2 describes the situation better, and why does the difference matter to a client that wants to retry?**
No, returning `500` from the Enrollment Service is misleading because `500` claims _"a bug in this service"_, when the Enrollment Service itself worked fine and the upstream service failed. **`502 Bad Gateway`** describes the situation accurately (_"the service it called gave a wrong answer"_). This distinction helps operators pinpoint which service is broken and lets clients decide whether to retry safely (if idempotent) or back off while the upstream dependency recovers.

---

## Challenge · A clearer Enrollment Service

### Changes made in `enrollment_service.py`

1. **Upstream 5xx handling (`502 Bad Gateway`):** When `reply.status_code >= 500`, `fetch_course` logs an `ERROR` with the course code and `upstream_status`, and raises `HTTPException(502, "The Courses Service failed to answer correctly")` instead of letting `raise_for_status()` trigger an unhandled `500`.
2. **Slow call warning (`SLOW_MS`):** Reads `SLOW_MS` (default `500` ms) and logs a `WARNING` (`"slow call to courses service"`) whenever `fetch_course` takes longer than `SLOW_MS` (verified with `COURSES_DELAY=0.8`).

### Verification after the challenge (`COURSES_FAIL_RATE=0.2`)

**Output of `analyze_logs.py` showing `502` instead of `500` in Enrollment Service:**

```text
Requests by service and status:
  courses     200  68
  courses     404  14
  courses     500  18
  enrollment  201  64
  enrollment  404  14
  enrollment  409   4
  enrollment  502  18
```

**Traced failed request after the fix (`python analyze_logs.py courses.log enrollment.log --id 3d91b7c4e52a`):**

```text
2026-12-05T13:16:22.310 courses    ERROR   unhandled error              {'error': 'RuntimeError: simulated bug in the Courses Service'}
2026-12-05T13:16:22.311 courses    INFO    request                      {'method': 'GET', 'path': '/courses/BSWE4123', 'status': 500, 'duration_ms': 1.1}
2026-12-05T13:16:22.314 enrollment INFO    called courses service       {'code': 'BSWE4123', 'status': 500, 'duration_ms': 3.9}
2026-12-05T13:16:22.314 enrollment ERROR   courses service returned 5xx {'code': 'BSWE4123', 'upstream_status': 500}
2026-12-05T13:16:22.315 enrollment INFO    request                      {'method': 'POST', 'path': '/enrollments', 'status': 502, 'duration_ms': 4.8}
```