"""Lab Assignment 2 - a REST service for booking campus rooms.
Lab Assignment 3 - adds an optional delay to simulate a slow service.
Lab Assignment 4 - validation, one error format, request ids, JSON logs and a failure rate
(observability.py is reused from Lab 4)."""
import asyncio
import json
import os
import random
from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi import Path as PathParam
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import setup

app = FastAPI(title="Campus Room Booking Service")

# Lab Assignment 3: seconds to wait before every answer (0 = no delay)
DELAY = float(os.getenv("BOOKING_DELAY", "0"))


# Lab Assignment 4: share of requests that fail on purpose, as in Lab 4 (0.3 = 30 %)
FAIL_RATE = float(os.getenv("BOOKING_FAIL_RATE", "0"))


@app.middleware("http")
async def slow_down_or_fail(request: Request, call_next):
    if DELAY > 0:
        await asyncio.sleep(DELAY)       # await: does not block the other requests
    if random.random() < FAIL_RATE:
        raise RuntimeError("simulated bug in the Room Booking Service")
    return await call_next(request)


log = setup(app, "booking")      # after the middleware above, so it wraps it and catches its errors


ROOM_ID = r"^[A-Z]{1,5}\d{1,4}$"          # A101, B205, HALL1
BOOKING_ID = r"^[a-z0-9-]{2,40}$"         # b1, exam-ex1001


class Room(BaseModel):
    """One room that can be booked."""
    room_id: str = Field(pattern=ROOM_ID, examples=["B205"])
    building: str = Field(min_length=1, examples=["Science"])
    capacity: int = Field(ge=1, le=500, examples=[30])


class Booking(BaseModel):
    """One booking of one room, on one day, from start_hour to end_hour."""
    room_id: str = Field(pattern=ROOM_ID, examples=["B205"])
    day: date = Field(examples=["2027-01-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    purpose: str = Field(min_length=3, examples=["Study group"])

    @field_validator("day")
    @classmethod
    def not_in_past(cls, day: date) -> date:
        if day < date.today():
            raise ValueError("day must not be in the past")
        return day

    # A field validator (not a model validator), so it runs together with the other checks
    # and the client gets every problem in one 422.
    @field_validator("end_hour")
    @classmethod
    def end_after_start(cls, end_hour: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and end_hour <= start:
            raise ValueError("end_hour must be after start_hour")
        return end_hour


# The data lives in the memory of this process.
rooms: dict[str, Room] = {}
bookings: dict[str, Booking] = {}

# Lab Assignment 3: the data is also saved to a file, so it survives a restart.
DATA_FILE = Path(os.getenv("BOOKING_DATA_FILE", "booking_data.json"))


def save() -> None:
    data = {"rooms": {k: v.model_dump(mode="json") for k, v in rooms.items()},
            "bookings": {k: v.model_dump(mode="json") for k, v in bookings.items()}}
    DATA_FILE.write_text(json.dumps(data, indent=2))


def load() -> None:
    if DATA_FILE.exists():
        data = json.loads(DATA_FILE.read_text())
        rooms.update({k: Room(**v) for k, v in data["rooms"].items()})
        # model_construct: old bookings may be in the past now, so do not validate them again
        bookings.update({k: Booking.model_construct(**{**v, "day": date.fromisoformat(v["day"])})
                         for k, v in data["bookings"].items()})


load()


def overlaps(a: Booking, b: Booking) -> bool:
    """Two bookings overlap if they share a room, a day, and at least one hour."""
    return (a.room_id == b.room_id and a.day == b.day
            and a.start_hour < b.end_hour and b.start_hour < a.end_hour)

# ---------- Rooms ----------

@app.post("/rooms", status_code=201)
def create_room(room: Room) -> Room:
    if room.room_id in rooms:
        raise HTTPException(status_code=409, detail=f"Room {room.room_id} already exists")
    rooms[room.room_id] = room
    save()
    return room


@app.get("/rooms")
def list_rooms() -> list[Room]:
    return list(rooms.values())


@app.get("/rooms/{room_id}")
def get_room(room_id: str = PathParam(pattern=ROOM_ID)) -> Room:
    if room_id not in rooms:
        raise HTTPException(status_code=404, detail=f"Room {room_id} not found")
    return rooms[room_id]


@app.get("/rooms/{room_id}/bookings")
def list_room_bookings(room_id: str = PathParam(pattern=ROOM_ID)) -> dict[str, Booking]:
    if room_id not in rooms:
        raise HTTPException(status_code=404, detail=f"Room {room_id} not found")
    return {bid: b for bid, b in bookings.items() if b.room_id == room_id}



# ---------- Bookings ----------

@app.put("/bookings/{booking_id}", status_code=201)
def put_booking(booking: Booking, response: Response,
                booking_id: str = PathParam(pattern=BOOKING_ID)) -> Booking:
    if booking.room_id not in rooms:
        raise HTTPException(status_code=404, detail=f"Room {booking.room_id} not found")

    if booking_id in bookings:
        if bookings[booking_id] == booking:          # the same request sent again
            log.info("same booking sent again", extra={"fields": {"booking_id": booking_id}})
            response.status_code = 200
            return bookings[booking_id]
        raise HTTPException(status_code=409,
                            detail=f"Booking id {booking_id} is already used for a different booking")

    for other_id, other in bookings.items():
        if overlaps(booking, other):
            raise HTTPException(status_code=409,
                                detail=f"Overlaps with booking {other_id} "
                                       f"({other.start_hour}-{other.end_hour})")

    bookings[booking_id] = booking
    save()
    log.info("booking created", extra={"fields": {"booking_id": booking_id, "room_id": booking.room_id}})
    return booking


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str = PathParam(pattern=BOOKING_ID)) -> Booking:
    if booking_id not in bookings:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    return bookings[booking_id]


@app.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: str = PathParam(pattern=BOOKING_ID)) -> Response:
    if booking_id not in bookings:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    del bookings[booking_id]
    save()
    return Response(status_code=204)
