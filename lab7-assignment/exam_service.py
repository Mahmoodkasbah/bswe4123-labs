# Exam Scheduler Service - port 8002
# schedules an exam by booking a room in the Room Booking Service
# Lab Assignment 5: Idempotency-Key on POST /exams, and LOSE_FIRST_REPLY to test lost replies
# Lab Assignment 6: after a booking, publish an exam.scheduled event (no waiting for the consumers)
# Lab Assignment 7: /health/live, and /health/ready only when the Room Booking Service answers

import asyncio
import hashlib
import os
from datetime import date

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from messaging import publish
from observability import request_id, setup

ROOMS_URL = os.getenv("ROOMS_URL", "http://localhost:8001")
TIMEOUT = float(os.getenv("ROOMS_TIMEOUT", "2.0"))
LOSE_FIRST_REPLY = os.getenv("LOSE_FIRST_REPLY") == "1"

app = FastAPI(title="Exam Scheduler Service")
seen = set()


@app.middleware("http")
async def lose_first_reply(request: Request, call_next):
    # the exam is booked first, then the reply of the first attempt waits 3 s
    # so the client times out -> a lost reply
    response = await call_next(request)
    rid = request.headers.get("X-Request-ID")
    if LOSE_FIRST_REPLY and request.method == "POST" and rid and rid not in seen:
        seen.add(rid)
        await asyncio.sleep(3)
    return response


log = setup(app, "exams")
rooms_api = httpx.Client(base_url=ROOMS_URL, timeout=TIMEOUT)


class Exam(BaseModel):
    exam_id: str = Field(pattern=r"^[A-Z]{4}\d{4}-(MID|FIN)$", examples=["BSWE4321-FIN"])
    date: date
    slot: int = Field(ge=1, le=4)
    room: str = Field(pattern=r"^[A-Z]\d{3}$", examples=["B201"])
    students: int = Field(ge=1, le=500)


exams = {}
saved = {}   # key -> {"fingerprint": ..., "body": ...}


def call_rooms(method, path, body=None):
    try:
        reply = rooms_api.request(method, path, json=body, headers={"X-Request-ID": request_id()})
    except httpx.TimeoutException:
        raise HTTPException(504, "The Room Booking Service did not answer in time")
    except httpx.ConnectError:
        raise HTTPException(503, "The Room Booking Service is unavailable")
    log.info("called room service", extra={"fields": {"method": method, "path": path, "status": reply.status_code}})
    if reply.status_code >= 500:
        raise HTTPException(502, "The Room Booking Service failed to answer correctly")
    return reply


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    # without the Room Booking Service no exam can be scheduled
    try:
        rooms_api.get("/health/live", timeout=1.0).raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(503, "The Room Booking Service is not reachable")
    return {"status": "ready"}


@app.post("/exams", status_code=201)
def schedule(exam: Exam, response: Response, idempotency_key: str | None = Header(default=None)):
    fingerprint = hashlib.sha256(exam.model_dump_json().encode()).hexdigest()

    if idempotency_key and idempotency_key in saved:
        if saved[idempotency_key]["fingerprint"] != fingerprint:
            raise HTTPException(422, "This Idempotency-Key was already used for a different request")
        log.info("idempotent replay", extra={"fields": {"key": idempotency_key}})
        response.headers["Idempotent-Replayed"] = "true"
        return saved[idempotency_key]["body"]

    room = call_rooms("GET", f"/rooms/{exam.room}")
    if room.status_code == 404:
        raise HTTPException(404, f"Room {exam.room} not found")
    capacity = room.json()["capacity"]
    if exam.students > capacity:
        raise HTTPException(422, f"Room {exam.room} has {capacity} seats but the exam has {exam.students} students")
    if exam.exam_id in exams:
        raise HTTPException(409, f"Exam {exam.exam_id} is already scheduled")

    booking = call_rooms("POST", "/bookings", {"exam_id": exam.exam_id, "room": exam.room,
                                               "date": str(exam.date), "slot": exam.slot})
    if booking.status_code == 409:
        raise HTTPException(409, booking.json()["error"]["message"])

    body = {**exam.model_dump(mode="json"), "booking_id": booking.json()["booking_id"]}
    exams[exam.exam_id] = body
    if idempotency_key:          # save only a successful answer
        saved[idempotency_key] = {"fingerprint": fingerprint, "body": body}
    log.info("exam scheduled", extra={"fields": {"exam_id": exam.exam_id, "room": exam.room, "key": idempotency_key}})

    # tell the notifier and the timetable, without waiting for them
    try:
        mid = publish("exam.scheduled", {**body, "request_id": request_id()})
        log.info("event published", extra={"fields": {"exam_id": exam.exam_id, "message_id": mid}})
    except Exception as error:      # broker down: the exam is still scheduled
        log.error("event NOT published", extra={"fields": {"exam_id": exam.exam_id, "error": type(error).__name__}})
    return body


@app.get("/exams/{exam_id}")
def show(exam_id: str):
    if exam_id not in exams:
        raise HTTPException(404, f"Exam {exam_id} is not scheduled")
    return exams[exam_id]
