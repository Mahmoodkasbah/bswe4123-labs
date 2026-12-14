# exams.py - command line client for the Exams Office
#
#   python exams.py rooms
#   python exams.py schedule 
#   python exams.py show BSWE4321-FIN
#   python exams.py schedule-batch exams.csv
#   python exams.py check

import argparse
import hashlib
import json
import time
import uuid
from datetime import datetime

import httpx

ROOMS_URL = "http://127.0.0.1:8001"
EXAMS_URL = "http://127.0.0.1:8002"
TIMEOUT = 2.0
RETRIES = 3
LOG_FILE = "client.log"


def is_replayed(reply) -> bool:
    return (reply.headers.get("Idempotent-Replayed") or "").lower() == "true"


def log(level, message, rid, **fields):
    # same JSON format as the services
    line = {"time": datetime.now().isoformat(timespec="milliseconds"), "level": level,
            "service": "client", "request_id": rid, "message": message, **fields}
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def call(method, url, body=None, key=None):
    rid = uuid.uuid4().hex[:12]          # same request id on every attempt
    headers = {"X-Request-ID": rid}
    if key:
        headers["Idempotency-Key"] = key   # same key on every attempt

    # GET is safe to repeat, POST only when it has a key
    tries = RETRIES if (method == "GET" or key) else 1
    path = url.replace(ROOMS_URL, "").replace(EXAMS_URL, "")
    start = time.perf_counter()

    for attempt in range(1, tries + 1):
        try:
            reply = httpx.request(method, url, json=body, headers=headers, timeout=TIMEOUT)
            if reply.status_code == 409 and reply.headers.get("Retry-After"):
                # the first attempt is still being done on the server: wait and ask again
                reason = "still in progress"
            elif reply.status_code < 500:
                log("INFO", "request", rid, method=method, path=path, status=reply.status_code,
                    attempts=attempt, replayed=is_replayed(reply),
                    duration_ms=round((time.perf_counter() - start) * 1000, 1))
                return reply, rid
            else:
                reason = f"status {reply.status_code}"
        except httpx.TimeoutException:
            reason = "timeout"
        except httpx.ConnectError:
            reason = "cannot connect"
        log("WARNING", "attempt failed", rid, attempt=attempt, reason=reason)
        if attempt < tries:
            time.sleep(0.5 * attempt)

    log("ERROR", "no answer", rid, method=method, path=path, attempts=tries)
    return None, rid


def show_result(reply, rid, ok_text):
    if reply is None:
        print(f"?  unknown - no answer, the exam may or may not be booked   [request {rid}]")
        return False
    if reply.status_code < 300:
        extra = " (already done, answer replayed)" if is_replayed(reply) else ""
        print(f"OK {reply.status_code}  {ok_text}{extra}   [request {rid}]")
        return True
    try:
        error = reply.json()["error"]
    except (ValueError, KeyError, TypeError):
        error = {"message": reply.text[:100] or reply.reason_phrase}
    print(f"X  {reply.status_code}  {error['message']}   [request {rid}]")
    for d in error.get("details", []):
        print(f"      {d['field']}: {d['problem']}")
    return False


def exam_body(exam_id, day, slot, room, students):
    if slot.isdigit():
        slot = int(slot)
    if students.isdigit():
        students = int(students)
    return {"exam_id": exam_id, "date": day, "slot": slot, "room": room, "students": students}


def rooms_cmd(args):
    reply, rid = call("GET", f"{ROOMS_URL}/rooms")
    if show_result(reply, rid, "rooms:"):
        for r in reply.json():
            print(f"     {r['id']}  {r['capacity']} seats")


def schedule_cmd(args):
    key = uuid.uuid4().hex     # one new key for this operation
    body = exam_body(args.exam_id, args.date, args.slot, args.room, args.students)
    reply, rid = call("POST", f"{EXAMS_URL}/exams", body, key)
    show_result(reply, rid, f"{args.exam_id} booked in {args.room} on {args.date} slot {args.slot}")


def show_cmd(args):
    reply, rid = call("GET", f"{EXAMS_URL}/exams/{args.exam_id}")
    if show_result(reply, rid, args.exam_id):
        e = reply.json()
        print(f"     room {e['room']}, {e['date']} slot {e['slot']}, {e['students']} students, booking #{e['booking_id']}")


def batch_cmd(args):
    counts = {"new": 0, "replayed": 0, "rejected": 0, "unknown": 0}
    with open(args.file, encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]

    for n, line in enumerate(lines, 1):
        parts = [p.strip() for p in line.split(",")]
        if len(parts) != 5:
            print(f"[{n}/{len(lines)}] skipped malformed row: {line}", flush=True)
            continue
        exam_id, day, slot, room, students = parts
        # the key comes from the exam id, so running the file again sends the same key
        key = "exam-" + hashlib.sha256(exam_id.encode()).hexdigest()[:24]
        reply, rid = call("POST", f"{EXAMS_URL}/exams", exam_body(exam_id, day, slot, room, students), key)

        if reply is None:
            result = "unknown"
        elif is_replayed(reply):
            result = "replayed"
        elif reply.status_code < 300:
            result = "new"
        else:
            result = "rejected"
        counts[result] += 1
        status = reply.status_code if reply is not None else "---"
        print(f"[{n}/{len(lines)}] {exam_id} {room} -> {status} {result}   [request {rid}]", flush=True)

    print(counts)


def check_cmd(args):
    # count the bookings of every exam in the Room Booking Service
    reply, rid = call("GET", f"{ROOMS_URL}/bookings")
    if not show_result(reply, rid, "bookings"):
        return
    count = {}
    for b in reply.json():
        count[b["exam_id"]] = count.get(b["exam_id"], 0) + 1
    double = [e for e in count if count[e] > 1]
    print(f"     {len(reply.json())} bookings for {len(count)} exams, exams booked twice: {len(double)} {double}")


parser = argparse.ArgumentParser(description="client for the exams office")
sub = parser.add_subparsers(required=True)

p = sub.add_parser("rooms")
p.set_defaults(func=rooms_cmd)

p = sub.add_parser("schedule")
p.add_argument("exam_id")
p.add_argument("date")
p.add_argument("slot")
p.add_argument("room")
p.add_argument("students")
p.set_defaults(func=schedule_cmd)

p = sub.add_parser("show")
p.add_argument("exam_id")
p.set_defaults(func=show_cmd)

p = sub.add_parser("schedule-batch")
p.add_argument("file")
p.set_defaults(func=batch_cmd)

p = sub.add_parser("check")
p.set_defaults(func=check_cmd)

args = parser.parse_args()
args.func(args)
