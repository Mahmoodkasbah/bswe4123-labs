# Lab 5 - Building a Client for a Distributed Service

**Name:** محمود كسبة
**Student ID:** 120220219
**Instructor:** Esraa Ferwana

In this folder: `enrollment_service.py` (updated with idempotency keys and the challenge), `uni.py` (the client), `make_batch.py`, and `observability.py`, `courses_service.py`, `analyze_logs.py` which I copied from Lab 4 without changes.

Note: the request ids and keys are random, so they will be different in every run.

---

## Read the code questions

**1. Why does the service compare a fingerprint of the body and not only the key?**
Because the same key should always mean the same request. If the client uses the same key again by mistake but with another student or course, the service should not send back the old answer, otherwise the user thinks the new request was done. The fingerprint shows the body is different, so the service returns 422.

**2. What would go wrong if a 503 was saved?**
503 means the service was not available for a moment and nothing was done. If we save it, every retry with the same key will get the same 503 again, even when the Courses Service is back. So the student would never be enrolled. That's why only successful answers are saved.

**3. Why is lose_first_reply a lost reply and not a lost request?**
Because it calls `call_next` first, so the enrollment is already saved, and after that it waits 3 seconds. The request arrived and the work happened, only the reply is late. If the request was lost, the work would not happen at all.

**4. Which operations does call retry? Why is a POST without a key never retried?**
It retries GET, PUT and DELETE because they are idempotent, and any request that has an Idempotency-Key (or when we use --force-retry). POST without a key is not retried because after a timeout we don't know if the server did the work or not, and sending it again can do it two times.

**5. Why does the client keep the same X-Request-ID and Idempotency-Key on every attempt?**
The same request id helps me follow all the attempts of one operation in the logs. The same key tells the service that the second attempt is the same operation, so it returns the saved answer and doesn't do the work again.

**6. Why does the client print UNKNOWN and not failed?**
Because no answer doesn't mean it failed. Maybe the work was done and only the reply got lost. If the client says "failed", the user will try again and maybe repeat it. In Experiment 2 the first student got UNKNOWN but he was actually enrolled.

---

## Experiment 1 - The client, end to end

| Command                                                 | Status | What the client printed                                                                                                     |
| ------------------------------------------------------- | ------ | --------------------------------------------------------------------------------------------------------------------------- |
| add-course BSWE4321 "Distributed Software Systems" 2 40 | 200    | OK 200 course BSWE4321 saved                                                                                                |
| add-course bswe "x" 9 0                                 | 422    | X 422 The request is not valid, with 3 details: code doesn't match the pattern, credits must be <= 6, capacity must be >= 1 |
| courses                                                 | 200    | OK 200 courses: BSWE4321 Distributed Software Systems credits 2 capacity 40                                                 |
| enroll 120201234 BSWE4321                               | 201    | OK 201 120201234 enrolled in BSWE4321                                                                                       |
| enroll 120201234 BSWE4321                               | 409    | X 409 The student is already enrolled                                                                                       |
| enroll 12020 BSWE9999                                   | 422    | X 422 The request is not valid, student_id should be 9 digits                                                               |
| schedule 120201234                                      | 200    | OK 200 schedule of 120201234: BSWE4321 Distributed Software Systems                                                         |

Trail of the first enroll (`python analyze_logs.py client.log enrollment.log courses.log --id da3ddc6d999b`):

```
16:19:40.544  courses    INFO  request                {"method": "GET", "path": "/courses/{code}", "status": 200, "duration_ms": 0.8}
16:19:40.545  enrollment INFO  called courses service {"code": "BSWE4321", "status": 200, "duration_ms": 3.6}
16:19:40.545  enrollment INFO  student enrolled       {"student_id": "120201234", "code": "BSWE4321", "key": "aeb8dbd8..."}
16:19:40.545  enrollment INFO  request                {"method": "POST", "path": "/enrollments", "status": 201, "duration_ms": 6.0}
16:19:40.547  client     INFO  request                {"method": "POST", "path": "/enrollments", "status": 201, "attempts": 1, "replayed": false, "duration_ms": 42.5}
```

One command gave 5 log lines in 3 services (client, enrollment and courses), and all of them have the same request id.

The second enroll had a new key but it was still rejected. I think this is correct, because the key only stops the same operation from running twice. The second command is a new operation, so the service checked it like normal and the rule "student can't enroll twice" rejected it with 409. The key doesn't replace the rules of the service.

---

## Experiment 2 - The lost reply (LOSE_FIRST_REPLY=1)

| How the client sent it | What the client printed                                    | Was the student enrolled? | Was the client right?                              |
| ---------------------- | ---------------------------------------------------------- | ------------------------- | -------------------------------------------------- |
| No key, no retry       | ? no answer: the outcome is UNKNOWN                        | Yes                       | Yes, it didn't say failed, it said it doesn't know |
| No key, forced retry   | X 409 The student is already enrolled                      | Yes (one time)            | No, it showed an error but the enrollment worked   |
| With a key (default)   | OK 201 ... enrolled (answer replayed: it was already done) | Yes (one time)            | Yes                                                |

Trail of the third one (`--id a8d96114ca71`):

```
16:19:55.018  enrollment INFO     called courses service {"code": "BSWE4321", "status": 200}
16:19:55.018  enrollment INFO     student enrolled       {"student_id": "120200003", "key": "34df1b0f..."}
16:19:55.018  courses    INFO     request                {"method": "GET", "path": "/courses/{code}", "status": 200}
16:19:57.015  client     WARNING  attempt failed         {"attempt": 1, "reason": "timeout"}
16:19:57.526  enrollment INFO     idempotent replay      {"key": "34df1b0f..."}
16:19:57.526  enrollment INFO     request                {"method": "POST", "path": "/enrollments", "status": 201, "duration_ms": 1.2}
16:19:57.527  client     INFO     request                {"status": 201, "attempts": 2, "replayed": true, "duration_ms": 2546.3}
16:19:58.020  enrollment INFO     request                {"method": "POST", "path": "/enrollments", "status": 201, "duration_ms": 3006.8}
```

What each line means:

- Lines 1 to 3: the first attempt arrived, the service asked the Courses Service and saved the enrollment.
- Line 4: the service held the reply for 3 s, so the client timed out after 2 s.
- Lines 5 and 6: the client waited 0.5 s and tried again with the same key. The service found the key and sent the saved answer back (only 1.2 ms), without enrolling again.
- Line 7: the client got 201 on the second attempt and printed that it was already done.
- Line 8: this is the late reply of the first attempt, it left after 3 s but the client wasn't waiting for it anymore.

In the second case nothing was enrolled twice, but the user saw an error. A forced retry can do real harm in something like a payment, for example paying the university fees with POST /payments. If the reply is lost and the client retries without a key, the student pays two times. Here it was ok only because the service checks "already enrolled".

---

## Experiment 3 - Time seen by the client and by the services

COURSES_DELAY=0.3 and 40 enrollments:

| Seen by    | Request           | p50 (ms) | p95 (ms) |
| ---------- | ----------------- | -------- | -------- |
| client     | POST /enrollments | 315.4    | 322.4    |
| enrollment | POST /enrollments | 304.4    | 308.2    |
| courses    | GET /courses/{id} | 301.0    | 303.1    |

- From courses to enrollment it's about 3 to 5 ms more. The enrollment service waits for courses (the 300 ms delay) and then adds its own work: the HTTP call, reading the JSON, checking the capacity and writing the log.
- From enrollment to client it's about 11 to 14 ms more. The client opens a new connection for each request, sends it over the network, waits for the reply to come back and writes its own log.

The number that matters for the student is the client one, because this is how long he really waits. The services can't see the network time or the retries of the client. In Experiment 2 the service saw 1.2 ms but the user waited about 2.5 s. So the team should measure at the client too, not only in the services.

---

## Experiment 4 - A batch that is safe to run twice

| Run                         | ok                                       | replayed | rejected | unknown |
| --------------------------- | ---------------------------------------- | -------- | -------- | ------- |
| Step 2, stopped with Ctrl+C | 19 lines printed, stopped during line 20 | -        | -        | -       |
| Step 3, same command again  | 20                                       | 20       | 0        | 0       |
| Step 4, again with --no-key | 0                                        | 0        | 40       | 0       |

The second run sends the same keys because enroll-batch makes the key from the file name and the line (sha256 of "batch.csv:line"), not a random value. So the same line always gets the same key and the service knows which lines were already done. If it used uuid4() like enroll, every run would have new keys and the service would think each line is new. Then the first 20 lines would come back as 409 rejected, and I wouldn't know if it's "already done" or a real problem. And for an operation that has no check like "already enrolled", it would be done two times.

About the line that was running when I pressed Ctrl+C: line 20 already reached the server, and the server finished it and enrolled the student, but the client stopped before getting the reply. In the second run the same key was sent for line 20, so the service returned the saved answer and it was counted as replayed. That's why replayed = 20 (lines 1 to 20). In step 4 there were no keys, so all 40 were treated as new and rejected as already enrolled.

So retrying until we get an answer (at-least-once) plus idempotency gives us the same effect as exactly-once.

---

## Challenge - Make the keys robust

### 1. Keys expire

I saved the time with each reply. If the key is older than IDEMPOTENCY_TTL seconds (default is one day), the service deletes it and treats it as a new key.

My test with IDEMPOTENCY_TTL=5:

```
$ python uni.py enroll 120209999 BSWE4321 --key ttl-test-01
OK 201  120209999 enrolled in BSWE4321
$ (after 2 s) same command
OK 201  120209999 enrolled in BSWE4321 (answer replayed: it was already done)
$ (after 6 s) same command
X  409  The student is already enrolled     <- key expired so it was handled as a new request
```

This means the client can only retry safely while the key is still saved. After the TTL the service forgot the key, so a late retry becomes a new operation. Here the "already enrolled" check saved us, but in other operations it could be done twice. So the client must finish its retries before the TTL. Our client finishes all retries in a few seconds, which is much less than one day.

### 2. Two attempts at the same time

I started courses with COURSES_DELAY=2 and ran the same `enroll ... --key test-key-01` in two terminals almost together. I used COURSES_TIMEOUT=5 and UNI_TIMEOUT=5 because with the default 2 s timeout the client times out before the 2 s of work finishes and starts retrying by itself, and that makes the test confusing.

|                  | Terminal 1      | Terminal 2                                                     |
| ---------------- | --------------- | -------------------------------------------------------------- |
| Before my change | OK 201 enrolled | X 409 The student is already enrolled                          |
| After my change  | OK 201 enrolled | X 409 A request with this Idempotency-Key is still in progress |

Before the change, the key was saved only after the work. So both requests checked the key while the first one was still waiting for courses, both didn't find it, and both started the work. The second one was only stopped by the "already enrolled" check. Without that check it would be done twice.

What I changed (the claim_key function): with a threading.Lock, the service checks the key and if it's new it saves it as "in_progress" before doing the work. Now the second request gets 409 "still in progress" right away. If the work succeeds, the key becomes "done" with the saved reply. If the work fails (like 404 or 503), the key is removed so the client can retry later. I also added another lock (seats_lock) around checking the capacity and adding the student, so two threads can't take the last seat at the same time.

### 3. Bonus - faster batch

I added --workers N to enroll-batch, it uses a ThreadPoolExecutor to send N lines at the same time. I used a lock for the counters and the printing.

| Workers | Result      | Time   |
| ------- | ----------- | ------ |
| 1       | ok 40       | 12.7 s |
| 8       | ok 40       | 1.7 s  |
| 8 again | replayed 40 | 0.3 s  |

With 8 workers it's about 7 times faster, because the 300 ms waits for the Courses Service happen at the same time (like we saw in Lecture 3 with threads). And it's still safe to run twice, because the key depends only on the line and not on which thread sends it, so in the second run all 40 were replayed.
