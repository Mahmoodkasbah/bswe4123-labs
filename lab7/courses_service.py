"""Lab 2 - a REST service that manages university courses.
Lab 3 - adds an optional delay to simulate a slow service.
Lab 4 - stricter validation, one error format, JSON logs and request ids.
Lab 7 - health endpoints (live and ready) for Docker."""
import asyncio
import os
import random
import socket

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator

from observability import setup

app = FastAPI(title="Courses Service")

DELAY = float(os.getenv("COURSES_DELAY", "0"))
FAIL_RATE = float(os.getenv("COURSES_FAIL_RATE", "0"))


@app.middleware("http")
async def slow_down_or_fail(request: Request, call_next):
    if DELAY > 0:
        await asyncio.sleep(DELAY)
    if random.random() < FAIL_RATE:
        raise RuntimeError("simulated bug in the Courses Service")
    return await call_next(request)


log = setup(app, "courses")


class Course(BaseModel):
    """What a client sends and receives for one course."""
    code: str = Field(pattern=r"^[A-Z]{4}\d{4}$", examples=["BSWE4321"])
    title: str = Field(min_length=3, max_length=100, examples=["Distributed Software Systems"])
    credits: int = Field(ge=1, le=4, examples=[2])
    capacity: int = Field(ge=1, le=300, examples=[40])

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("the title cannot be only spaces")
        return value.strip()


courses: dict[str, Course] = {}


@app.get("/health/live")
def live():
    """Is the process running? If this fails, restart the container."""
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    """Can it serve requests now? The courses live in memory, so yes once it is running."""
    return {"status": "ready", "container": socket.gethostname(), "courses": len(courses)}


@app.get("/courses")
def list_courses() -> list[Course]:
    return list(courses.values())


@app.get("/courses/{code}")
def get_course(code: str) -> Course:
    if code not in courses:
        log.info("course not found", extra={"fields": {"code": code}})
        raise HTTPException(status_code=404, detail=f"Course {code} not found")
    return courses[code]


@app.post("/courses", status_code=201)
def create_course(course: Course) -> Course:
    if course.code in courses:
        raise HTTPException(status_code=409, detail=f"Course {course.code} already exists")
    courses[course.code] = course
    log.info("course created", extra={"fields": {"code": course.code, "capacity": course.capacity}})
    return course


@app.put("/courses/{code}")
def replace_course(code: str, course: Course) -> Course:
    if course.code != code:
        raise HTTPException(status_code=400, detail="The code in the URL and in the body differ")
    created = code not in courses
    courses[code] = course
    log.info("course saved", extra={"fields": {"code": code, "created": created}})
    return course


@app.delete("/courses/{code}", status_code=204)
def delete_course(code: str) -> Response:
    if code not in courses:
        raise HTTPException(status_code=404, detail=f"Course {code} not found")
    del courses[code]
    log.info("course deleted", extra={"fields": {"code": code}})
    return Response(status_code=204)