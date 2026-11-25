"""Lab Assignment 3 - Room Booking Service (with configurable delay)."""
import asyncio
from datetime import date
import os

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, model_validator

app = FastAPI(title="Campus Room Booking Service")

# تأخير اختياري لمحاكاة بطء خدمة الحجز (الخطوة 4)
DELAY = float(os.getenv("BOOKINGS_DELAY", "0"))


@app.middleware("http")
async def slow_down(request: Request, call_next):
    if DELAY > 0:
        await asyncio.sleep(DELAY)
    return await call_next(request)


class Room(BaseModel):
    id: str = Field(min_length=2, examples=["B205"])
    building: str = Field(min_length=2, examples=["Engineering"])
    capacity: int = Field(ge=1, examples=[40])


class BookingRequest(BaseModel):
    room_id: str = Field(min_length=2, examples=["B205"])
    day: date = Field(examples=["2026-12-10"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    purpose: str = Field(min_length=2, examples=["Exam BSWE4321"])

    @model_validator(mode="after")
    def validate_hours(self):
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be greater than start_hour")
        return self


class Booking(BookingRequest):
    id: str


# قاعات افتراضية جاهزة عند تشغيل الخدمة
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
    return room


@app.get("/rooms")
def list_rooms() -> list[Room]:
    return list(rooms.values())


@app.get("/rooms/{room_id}")
def get_room(room_id: str) -> Room:
    if room_id not in rooms:
        raise HTTPException(status_code=404, detail=f"Room {room_id} not found")
    return rooms[room_id]


@app.put("/bookings/{booking_id}", response_model=Booking)
def create_or_retry_booking(booking_id: str, req: BookingRequest, response: Response):
    if req.room_id not in rooms:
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
            response.status_code = 200
            return existing
        raise HTTPException(
            status_code=409,
            detail=f"Booking {booking_id} already exists with different details",
        )

    for existing in bookings.values():
        if existing.room_id == req.room_id and existing.day == req.day:
            if req.start_hour < existing.end_hour and existing.start_hour < req.end_hour:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Room {req.room_id} is already booked on {req.day} "
                        f"from {existing.start_hour}:00 to {existing.end_hour}:00"
                    ),
                )

    booking = Booking(id=booking_id, **req.model_dump())
    bookings[booking_id] = booking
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
    return Response(status_code=204)