"""Lab Assignment 2 - Test script for the Campus Room Booking Service."""
import sys
import httpx

base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"


def show(label: str, response: httpx.Response):
    body = response.text if response.content else "(no body)"
    print(f"{label:<45} -> {response.status_code} {body}")


with httpx.Client(base_url=base, timeout=5.0) as client:
    print("=== 1. Rooms: success and error cases ===")
    room_b205 = {"id": "B205", "building": "Engineering", "capacity": 30}
    show("POST   /rooms (create B205)", client.post("/rooms", json=room_b205))
    show("POST   /rooms (duplicate B205)", client.post("/rooms", json=room_b205))
    show(
        "POST   /rooms (invalid capacity 0)",
        client.post("/rooms", json={"id": "C101", "building": "IT", "capacity": 0}),
    )
    show("GET    /rooms", client.get("/rooms"))
    show("GET    /rooms/B205", client.get("/rooms/B205"))
    show("GET    /rooms/UNKNOWN", client.get("/rooms/UNKNOWN"))

    print("\n=== 2. Bookings: creation and safe retry (Step 4) ===")
    bk1 = {
        "room_id": "B205",
        "day": "2026-11-20",
        "start_hour": 10,
        "end_hour": 12,
        "purpose": "Study group",
    }
    show("PUT    /bookings/bk-1 (1st send: 10-12)", client.put("/bookings/bk-1", json=bk1))
    show("PUT    /bookings/bk-1 (2nd retry: 10-12)", client.put("/bookings/bk-1", json=bk1))
    all_bookings = client.get("/bookings")
    show("GET    /bookings (count should be 1)", all_bookings)
    print(f"Total bookings stored after retry: {len(all_bookings.json())}")

    print("\n=== 3. Bookings: overlap, touching edge, and error cases ===")
    show(
        "PUT    /bookings/bk-1 (same id, diff data)",
        client.put("/bookings/bk-1", json={**bk1, "purpose": "Changed"}),
    )
    show(
        "PUT    /bookings/bk-2 (overlap 11-13)",
        client.put("/bookings/bk-2", json={**bk1, "start_hour": 11, "end_hour": 13}),
    )
    show(
        "PUT    /bookings/bk-2 (touching 12-13, OK)",
        client.put("/bookings/bk-2", json={**bk1, "start_hour": 12, "end_hour": 13}),
    )
    show(
        "PUT    /bookings/bk-3 (unknown room Z999)",
        client.put("/bookings/bk-3", json={**bk1, "room_id": "Z999"}),
    )
    show(
        "PUT    /bookings/bk-4 (end <= start: 15-13)",
        client.put("/bookings/bk-4", json={**bk1, "start_hour": 15, "end_hour": 13}),
    )
    show(
        "PUT    /bookings/bk-5 (hour > 20: 18-22)",
        client.put("/bookings/bk-5", json={**bk1, "start_hour": 18, "end_hour": 22}),
    )

    print("\n=== 4. Read and delete bookings ===")
    show("GET    /bookings/bk-1", client.get("/bookings/bk-1"))
    show("GET    /bookings/bk-999 (unknown booking)", client.get("/bookings/bk-999"))
    show("DELETE /bookings/bk-2", client.delete("/bookings/bk-2"))
    show("DELETE /bookings/bk-2 (already deleted)", client.delete("/bookings/bk-2"))