# Exam Scheduler Service - port 8002
# Lab Assignment 5: Idempotency-Key on POST /exams, and LOSE_FIRST_REPLY to test lost replies

import asyncio
import hashlib
import os
import threading
from datetime import date

import httpx
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from observability import request_id, setup

ROOMS_URL = os.getenv("ROOMS_URL", "http://127.0.0.1:8001")
TIMEOUT = float(os.getenv("ROOMS_TIMEOUT", "2.0"))
LOSE_FIRST_REPLY = os.getenv("LOSE_FIRST_REPLY") == "1"

app = FastAPI(title="Exam Scheduler Service")
seen = set()
lock = threading.Lock()


@app.middleware("http")
async def lose_first_reply(request: Request, call_next):
    # delay the reply only after a successful exam booking (201) on the first attempt
    rid = request.headers.get("X-Request-ID")
    with lock:
        already_seen = rid in seen
    should_lose = (
        LOSE_FIRST_REPLY
        and request.method == "POST"
        and request.url.path == "/exams"
        and bool(rid)
        and not already_seen
    )
    response = await call_next(request)
    if should_lose and response.status_code == 201:
        with lock:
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


@app.post("/exams", status_code=201)
def schedule(exam: Exam, response: Response, idempotency_key: str | None = Header(default=None)):
    fingerprint = hashlib.sha256(exam.model_dump_json().encode()).hexdigest()

    if idempotency_key:
        with lock:
            entry = saved.get(idempotency_key)
            if entry is None:
                # reserve the key now, so a retry that comes while we work does not book again
                saved[idempotency_key] = {"fingerprint": fingerprint, "body": None}
        if entry is not None:
            if entry["fingerprint"] != fingerprint:
                raise HTTPException(422, "This Idempotency-Key was already used for a different request")
            if entry["body"] is None:
                log.info("key in progress", extra={"fields": {"key": idempotency_key}})
                raise HTTPException(409, "A request with this Idempotency-Key is still in progress",
                                    headers={"Retry-After": "1"})
            log.info("idempotent replay", extra={"fields": {"key": idempotency_key}})
            response.headers["Idempotent-Replayed"] = "true"
            return entry["body"]

    try:
        body = book_exam(exam)
    except Exception:
        if idempotency_key:          # save only a successful answer: free the key again
            with lock:
                saved.pop(idempotency_key, None)
        raise

    with lock:
        if idempotency_key:
            saved[idempotency_key] = {"fingerprint": fingerprint, "body": body}
    log.info("exam scheduled", extra={"fields": {"exam_id": exam.exam_id, "room": exam.room, "key": idempotency_key}})
    return body


def book_exam(exam):
    room = call_rooms("GET", f"/rooms/{exam.room}")
    if room.status_code == 404:
        raise HTTPException(404, f"Room {exam.room} not found")
    capacity = room.json()["capacity"]
    if exam.students > capacity:
        raise HTTPException(422, f"Room {exam.room} has {capacity} seats but the exam has {exam.students} students")

    with lock:
        if exam.exam_id in exams:
            raise HTTPException(409, f"Exam {exam.exam_id} is already scheduled")

    booking = call_rooms("POST", "/bookings", {"exam_id": exam.exam_id, "room": exam.room,
                                               "date": str(exam.date), "slot": exam.slot})
    if booking.status_code == 409:
        raise HTTPException(409, booking.json()["error"]["message"])

    body = {**exam.model_dump(mode="json"), "booking_id": booking.json()["booking_id"]}
    with lock:
        exams[exam.exam_id] = body
    return body


@app.get("/exams/{exam_id}")
def show(exam_id: str):
    with lock:
        exam = exams.get(exam_id)
    if exam is None:
        raise HTTPException(404, f"Exam {exam_id} is not scheduled")
    return exam
