"""Lab Assignment 4 - Observable Room Booking Service."""
import asyncio
from datetime import date
import os
import random

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, ValidationInfo, field_validator

from observability import setup

app = FastAPI(title="Campus Room Booking Service")

DELAY = float(os.getenv("BOOKINGS_DELAY", "0"))
FAIL_RATE = float(os.getenv("BOOKINGS_FAIL_RATE", "0"))


@app.middleware("http")
async def slow_down_or_fail(request: Request, call_next):
    if DELAY > 0:
        await asyncio.sleep(DELAY)
    if random.random() < FAIL_RATE:
        raise RuntimeError("simulated bug in the Room Booking Service")
    return await call_next(request)


log = setup(app, "bookings")


class Room(BaseModel):
    id: str = Field(pattern=r"^[A-Z]{1,2}\d{3}$", examples=["B205"])
    building: str = Field(min_length=2, max_length=60, examples=["Engineering"])
    capacity: int = Field(ge=1, le=500, examples=[40])


class BookingRequest(BaseModel):
    room_id: str = Field(pattern=r"^[A-Z]{1,2}\d{3}$", examples=["B205"])
    day: date = Field(examples=["2026-12-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    purpose: str = Field(min_length=2, max_length=120, examples=["Exam BSWE4321"])

    @field_validator("day")
    @classmethod
    def day_not_in_past(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("day must not be in the past")
        return value

    @field_validator("end_hour")
    @classmethod
    def end_after_start(cls, value: int, info: ValidationInfo) -> int:
        start = info.data.get("start_hour")
        if start is not None and value <= start:
            raise ValueError("end_hour must be greater than start_hour")
        return value


class Booking(BookingRequest):
    id: str


rooms: dict[str, Room] = {
    "A101": Room(id="A101", building="Science", capacity=20),
    "B205": Room(id="B205", building="Engineering", capacity=40),
    "C301": Room(id="C301", building="IT", capacity=80),
}
bookings: dict[str, Booking] = {}


@app.post("/rooms", status_code=201)
def create_room(room: Room) -> Room:
    if room.id in rooms:
        raise HTTPException(status_code=409, detail=f"Room {room.id} already exists")
    rooms[room.id] = room
    log.info("room created", extra={"fields": {"room_id": room.id, "capacity": room.capacity}})
    return room


@app.get("/rooms")
def list_rooms() -> list[Room]:
    return list(rooms.values())


@app.get("/rooms/{room_id}")
def get_room(room_id: str) -> Room:
    if room_id not in rooms:
        log.info("room not found", extra={"fields": {"room_id": room_id}})
        raise HTTPException(status_code=404, detail=f"Room {room_id} not found")
    return rooms[room_id]


@app.put("/bookings/{booking_id}", response_model=Booking)
def create_or_retry_booking(booking_id: str, req: BookingRequest, response: Response):
    if req.room_id not in rooms:
        log.info("unknown room for booking", extra={"fields": {"room_id": req.room_id}})
        raise HTTPException(status_code=404, detail=f"Room {req.room_id} not found")

    if booking_id in bookings:
        existing = bookings[booking_id]
        if (
            existing.room_id == req.room_id
            and existing.day == req.day
            and existing.start_hour == req.start_hour
            and existing.end_hour == req.end_hour
            and existing.purpose == req.purpose
        ):
            log.info("booking retry matched", extra={"fields": {"booking_id": booking_id}})
            response.status_code = 200
            return existing
        raise HTTPException(
            status_code=409,
            detail=f"Booking {booking_id} already exists with different details",
        )

    for existing in bookings.values():
        if existing.room_id == req.room_id and existing.day == req.day:
            if req.start_hour < existing.end_hour and existing.start_hour < req.end_hour:
                log.info("booking overlap", extra={"fields": {"room_id": req.room_id, "day": str(req.day)}})
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Room {req.room_id} is already booked on {req.day} "
                        f"from {existing.start_hour}:00 to {existing.end_hour}:00"
                    ),
                )

    booking = Booking(id=booking_id, **req.model_dump())
    bookings[booking_id] = booking
    log.info("booking created", extra={"fields": {"booking_id": booking_id, "room_id": req.room_id}})
    response.status_code = 201
    return booking


@app.get("/bookings")
def list_bookings() -> list[Booking]:
    return list(bookings.values())


@app.get("/bookings/{booking_id}")
def get_booking(booking_id: str) -> Booking:
    if booking_id not in bookings:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    return bookings[booking_id]


@app.delete("/bookings/{booking_id}", status_code=204)
def delete_booking(booking_id: str) -> Response:
    if booking_id not in bookings:
        raise HTTPException(status_code=404, detail=f"Booking {booking_id} not found")
    del bookings[booking_id]
    log.info("booking deleted", extra={"fields": {"booking_id": booking_id}})
    return Response(status_code=204)