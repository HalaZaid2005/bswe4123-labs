"""Lab Assignment 2 - Campus Room Booking Service."""
from datetime import date

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

app = FastAPI(title="Campus Room Booking Service")


class Room(BaseModel):
    id: str = Field(min_length=2, examples=["B205"])
    building: str = Field(min_length=2, examples=["Engineering"])
    capacity: int = Field(ge=1, examples=[30])


class BookingRequest(BaseModel):
    room_id: str = Field(min_length=2, examples=["B205"])
    day: date = Field(examples=["2026-11-20"])
    start_hour: int = Field(ge=8, le=20, examples=[10])
    end_hour: int = Field(ge=8, le=20, examples=[12])
    purpose: str = Field(min_length=2, examples=["Study group"])

    @model_validator(mode="after")
    def validate_hours(self):
        # رفض الحجز بكود 422 إذا كانت ساعة النهاية قبل أو تساوي ساعة البداية
        if self.end_hour <= self.start_hour:
            raise ValueError("end_hour must be greater than start_hour")
        return self


class Booking(BookingRequest):
    id: str


rooms: dict[str, Room] = {}
bookings: dict[str, Booking] = {}


# --- عمليات القاعات (Rooms) ---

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


# --- عمليات الحجوزات (Bookings) ---

@app.put("/bookings/{booking_id}", response_model=Booking)
def create_or_retry_booking(booking_id: str, req: BookingRequest, response: Response):
    # 1) التحقق أن القاعة موجودة
    if req.room_id not in rooms:
        raise HTTPException(status_code=404, detail=f"Room {req.room_id} not found")

    # 2) معالجة إعادة الإرسال الآمنة (Idempotency - الخطوة 4)
    if booking_id in bookings:
        existing = bookings[booking_id]
        if (
            existing.room_id == req.room_id
            and existing.day == req.day
            and existing.start_hour == req.start_hour
            and existing.end_hour == req.end_hour
            and existing.purpose == req.purpose
        ):
            # نفس الطلب أُعيد إرساله: نرجع نفس الحجز بكود 200 دون إنشاء حجز ثانٍ
            response.status_code = 200
            return existing
        raise HTTPException(
            status_code=409,
            detail=f"Booking {booking_id} already exists with different details",
        )

    # 3) منع تداخل الأوقات لنفس القاعة وفي نفس اليوم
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