# Room Booking Service - port 8001
# keeps the rooms and the bookings of the exams
# Lab Assignment 7: /health/live and /health/ready

import asyncio
import os
import socket
import threading
from datetime import date

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from observability import setup

app = FastAPI(title="Room Booking Service")

DELAY = float(os.getenv("ROOMS_DELAY", "0"))


@app.middleware("http")
async def slow_down(request: Request, call_next):
    if DELAY > 0:
        await asyncio.sleep(DELAY)
    return await call_next(request)


log = setup(app, "rooms")

rooms = {
    "A101": {"id": "A101", "capacity": 40},
    "A102": {"id": "A102", "capacity": 40},
    "B201": {"id": "B201", "capacity": 80},
    "B202": {"id": "B202", "capacity": 80},
    "C301": {"id": "C301", "capacity": 120},
    "L001": {"id": "L001", "capacity": 200},
}


class Booking(BaseModel):
    exam_id: str = Field(pattern=r"^[A-Z]{4}\d{4}-(MID|FIN)$")
    room: str
    date: date
    slot: int = Field(ge=1, le=4)


bookings = []
lock = threading.Lock()


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    # the rooms are in memory, so it is ready once it runs
    return {"status": "ready", "container": socket.gethostname(), "bookings": len(bookings)}


@app.get("/rooms")
def list_rooms():
    return list(rooms.values())


@app.get("/rooms/{room_id}")
def get_room(room_id: str):
    if room_id not in rooms:
        raise HTTPException(404, f"Room {room_id} not found")
    return rooms[room_id]


@app.post("/bookings", status_code=201)
def book(b: Booking):
    if b.room not in rooms:
        raise HTTPException(404, f"Room {b.room} not found")
    with lock:
        for old in bookings:
            if old["room"] == b.room and old["date"] == str(b.date) and old["slot"] == b.slot:
                raise HTTPException(409, f"Room {b.room} is already booked on {b.date} slot {b.slot}")
        booking = {"booking_id": len(bookings) + 1, **b.model_dump(mode="json")}
        bookings.append(booking)
    log.info("room booked", extra={"fields": booking})
    return booking


@app.get("/bookings")
def list_bookings():
    return bookings
