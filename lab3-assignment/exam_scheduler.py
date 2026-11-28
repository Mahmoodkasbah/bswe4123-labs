"""Lab Assignment 3 - Exam Scheduler Service.

Books the smallest free room that is large enough for an exam, by calling the
Room Booking Service of Lab Assignment 2 over HTTP, with retries and exponential backoff.
"""
import logging
import os
import time
from datetime import date

import httpx
from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

# ---------- Settings (environment variables, with defaults for a laptop) ----------
BOOKING_URL = os.getenv("BOOKING_URL", "http://localhost:8000")
TIMEOUT = float(os.getenv("BOOKING_TIMEOUT", "2.0"))        # seconds per call
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))            # retries after the first try
BACKOFF = float(os.getenv("BACKOFF_SECONDS", "0.5"))        # first wait: 0.5, then 1, 2, 4 ...

app = FastAPI(title="Exam Scheduler Service")
booking_api = httpx.Client(base_url=BOOKING_URL, timeout=TIMEOUT)
log = logging.getLogger("uvicorn.error")                     # prints in the uvicorn terminal


class Exam(BaseModel):
    """One exam that needs a room."""
    exam_id: str = Field(min_length=1, examples=["E101"])
    course_code: str = Field(min_length=3, examples=["BSWE4321"])
    day: date = Field(examples=["2027-01-10"])
    start_hour: int = Field(ge=8, le=20, examples=[9])
    end_hour: int = Field(ge=8, le=20, examples=[11])
    students: int = Field(ge=1, examples=[35])

    @model_validator(mode="after")
    def end_after_start(self):
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be after start_hour")
        return self


# ---------- Calling the Room Booking Service with retries ----------

def call_booking(method: str, path: str, **kwargs) -> httpx.Response:
    """Send one request to the Room Booking Service.

    Retries with exponential backoff on a timeout, a connection error or a 5xx answer.
    Any other answer (2xx, 404, 409, 422 ...) is returned at once and never retried.
    After the last failed try it answers 503 to our own client.
    """
    for attempt in range(MAX_RETRIES + 1):
        try:
            reply = booking_api.request(method, path, **kwargs)
            if reply.status_code < 500:
                return reply                                   # success, 404 or 409: do not retry
            problem = f"answer {reply.status_code}"
        except httpx.TimeoutException:
            problem = "timeout"
        except httpx.TransportError:                           # connection refused, reset, ...
            problem = "connection error"

        if attempt == MAX_RETRIES:
            break
        wait = BACKOFF * 2 ** attempt                          # 0.5, 1, 2, 4 ...
        log.warning("%s %s failed (%s), retry %d/%d in %.1f s",
                    method, path, problem, attempt + 1, MAX_RETRIES, wait)
        time.sleep(wait)

    log.error("%s %s failed after %d tries (%s)", method, path, MAX_RETRIES + 1, problem)
    raise HTTPException(503, f"The Room Booking Service cannot be reached ({problem})")


# ---------- Endpoints ----------

@app.get("/config")
def config():
    return {"booking_url": BOOKING_URL, "timeout_seconds": TIMEOUT,
            "max_retries": MAX_RETRIES, "backoff_seconds": BACKOFF}


@app.post("/exams", status_code=201)
def schedule_exam(exam: Exam, response: Response):
    # The booking id comes from the exam id, so the same exam always uses the same booking.
    booking_id = f"exam-{exam.exam_id}"

    # 1. Already booked (the office sent the same exam again)? Return the same room.
    existing = call_booking("GET", f"/bookings/{booking_id}")
    if existing.status_code == 200:
        response.status_code = 200
        return {"exam_id": exam.exam_id, "booking_id": booking_id,
                "room_id": existing.json()["room_id"], "already_booked": True}

    # 2. The rooms that are large enough, smallest first.
    rooms = call_booking("GET", "/rooms").json()
    candidates = sorted((r for r in rooms if r["capacity"] >= exam.students),
                        key=lambda r: r["capacity"])

    # 3. Try to book them in that order. A 409 means the room is busy: try the next one.
    booking = {"room_id": "", "day": exam.day.isoformat(), "start_hour": exam.start_hour,
               "end_hour": exam.end_hour, "purpose": f"Exam {exam.course_code} ({exam.exam_id})"}
    for room in candidates:
        booking["room_id"] = room["room_id"]
        reply = call_booking("PUT", f"/bookings/{booking_id}", json=booking)
        if reply.status_code in (200, 201):
            return {"exam_id": exam.exam_id, "booking_id": booking_id,
                    "room_id": room["room_id"], "capacity": room["capacity"],
                    "already_booked": reply.status_code == 200}
        if reply.status_code in (404, 409):                    # room deleted or busy
            continue
        raise HTTPException(502, f"Unexpected answer {reply.status_code} from the Room Booking Service")

    raise HTTPException(409, f"No free room for {exam.students} students on {exam.day} "
                             f"from {exam.start_hour} to {exam.end_hour}")
