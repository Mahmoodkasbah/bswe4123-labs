"""Lab Assignment 3 - Exam Scheduler Service.
Lab Assignment 4 - validation, one error format, request ids, JSON logs and clear status codes
(observability.py is reused from Lab 4).

Books the smallest free room that is large enough for an exam, by calling the
Room Booking Service over HTTP, with retries and exponential backoff.
"""
import os
import time
from datetime import date

import httpx
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import request_id, setup

# ---------- Settings (environment variables, with defaults for a laptop) ----------
BOOKING_URL = os.getenv("BOOKING_URL", "http://localhost:8000")
TIMEOUT = float(os.getenv("BOOKING_TIMEOUT", "2.0"))        # seconds per call
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))            # retries after the first try
BACKOFF = float(os.getenv("BACKOFF_SECONDS", "0.5"))        # first wait: 0.5, then 1, 2 ...

app = FastAPI(title="Exam Scheduler Service")
log = setup(app, "scheduler")
booking_api = httpx.Client(base_url=BOOKING_URL, timeout=TIMEOUT)


class Exam(BaseModel):
    """One exam that needs a room. Every problem is reported together in one 422."""
    exam_id: str = Field(pattern=r"^EX\d{4}$", examples=["EX1001"])
    course_code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])
    day: date = Field(examples=["2027-01-10"])
    start_hour: int = Field(ge=8, le=20, examples=[9])
    end_hour: int = Field(ge=8, le=20, examples=[11])
    students: int = Field(ge=1, le=500, examples=[35])

    @field_validator("day")
    @classmethod
    def not_in_past(cls, day: date) -> date:
        if day < date.today():
            raise ValueError("day must not be in the past")
        return day

    # A field validator (not a model validator), so it runs together with the other checks.
    @field_validator("end_hour")
    @classmethod
    def end_after_start(cls, end_hour: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and end_hour <= start:
            raise ValueError("end_hour must be after start_hour")
        return end_hour


# ---------- Calling the Room Booking Service with retries ----------

def call_booking(method: str, path: str, **kwargs) -> httpx.Response:
    """Send one request to the Room Booking Service, with the same request id on every try.

    Retries a timeout, a connection error or a 5xx answer with exponential backoff.
    Any other answer (2xx, 404, 409 ...) is returned at once and never retried.
    After the last failed try: 504 if it timed out, 503 if it could not connect, 502 if it kept failing.
    """
    headers = {"X-Request-ID": request_id()}                # the same id on every try
    call = {"method": method, "path": path}
    for attempt in range(1, MAX_RETRIES + 2):
        start = time.perf_counter()
        try:
            reply = booking_api.request(method, path, headers=headers, **kwargs)
            log.info("called room booking service", extra={"fields": {
                **call, "attempt": attempt, "status": reply.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 1)}})
            if reply.status_code < 500:
                return reply
            reason, status = f"answer {reply.status_code}", 502
        except httpx.ConnectTimeout:                         # could not even connect (Windows)
            reason, status = "connection timeout", 503
        except httpx.TimeoutException:                       # connected, but no answer in time
            reason, status = "timeout", 504
        except httpx.TransportError:                         # connection refused, reset, ...
            reason, status = "connection error", 503

        if attempt <= MAX_RETRIES:
            wait = BACKOFF * 2 ** (attempt - 1)              # 0.5, 1, 2 ...
            log.warning("retrying call", extra={"fields": {
                **call, "attempt": attempt, "reason": reason, "wait_s": wait}})
            time.sleep(wait)

    log.error("gave up", extra={"fields": {**call, "attempts": MAX_RETRIES + 1,
                                           "reason": reason, "status": status}})
    messages = {502: "The Room Booking Service kept answering with an error",
                503: "The Room Booking Service cannot be reached",
                504: "The Room Booking Service is too slow"}
    raise HTTPException(status, f"{messages[status]} ({reason}, {MAX_RETRIES + 1} tries)")


def unexpected(reply: httpx.Response) -> HTTPException:
    """The Room Booking Service refused our request: a bug between the services, not bad input."""
    return HTTPException(502, f"Unexpected answer {reply.status_code} from the Room Booking Service")


# ---------- Endpoints ----------

@app.get("/config")
def config():
    return {"booking_url": BOOKING_URL, "timeout_seconds": TIMEOUT,
            "max_retries": MAX_RETRIES, "backoff_seconds": BACKOFF}


@app.post("/exams", status_code=201)
def schedule_exam(exam: Exam, response: Response):
    # The booking id comes from the exam id, so the same exam always uses the same booking.
    booking_id = f"exam-{exam.exam_id.lower()}"

    # 1. Already booked (the office sent the same exam again)? Return the same room.
    existing = call_booking("GET", f"/bookings/{booking_id}")
    if existing.status_code == 200:
        response.status_code = 200
        return {"exam_id": exam.exam_id, "booking_id": booking_id,
                "room_id": existing.json()["room_id"], "already_booked": True}
    if existing.status_code != 404:
        raise unexpected(existing)

    # 2. The rooms that are large enough, smallest first.
    rooms_reply = call_booking("GET", "/rooms")
    if rooms_reply.status_code != 200:
        raise unexpected(rooms_reply)
    candidates = sorted((r for r in rooms_reply.json() if r["capacity"] >= exam.students),
                        key=lambda r: r["capacity"])

    # 3. Try to book them in that order. A 409 means the room is busy: try the next one.
    booking = {"room_id": "", "day": exam.day.isoformat(), "start_hour": exam.start_hour,
               "end_hour": exam.end_hour, "purpose": f"Exam {exam.course_code} ({exam.exam_id})"}
    for room in candidates:
        booking["room_id"] = room["room_id"]
        reply = call_booking("PUT", f"/bookings/{booking_id}", json=booking)
        if reply.status_code in (200, 201):
            log.info("exam booked", extra={"fields": {"exam_id": exam.exam_id, "room_id": room["room_id"]}})
            return {"exam_id": exam.exam_id, "booking_id": booking_id,
                    "room_id": room["room_id"], "capacity": room["capacity"],
                    "already_booked": reply.status_code == 200}
        if reply.status_code in (404, 409):                  # room deleted or busy
            continue
        raise unexpected(reply)

    log.info("no free room", extra={"fields": {"exam_id": exam.exam_id, "students": exam.students}})
    raise HTTPException(409, f"No free room for {exam.students} students on {exam.day} "
                             f"from {exam.start_hour} to {exam.end_hour}")

