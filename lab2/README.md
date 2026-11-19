# Lab 2: Your First REST Service

- **Name:** Hala Zuhair Zaid

---

## Part B · Read the Code Questions

1. **What does `Field(ge=1, le=6)` do for `credits`?**
   It enforces validation rules on `credits`: the value must be an integer greater than or equal to `1` and less than or equal to `6`. If a client sends anything outside `1..6` (or a non-integer), Pydantic automatically rejects it with `422`.
2. **Which function runs for `GET /courses/BSWE4321`, and how does `code` get its value?**
   The `get_course(code: str)` function runs. FastAPI extracts `"BSWE4321"` from the `{code}` path parameter in the URL and passes it into `code`.
3. **Why does `create_course` answer `409`, but `replace_course` never does?**
   `create_course` (`POST`) is meant to create a brand-new course, so it checks `if course.code in courses:` and raises `409 Conflict` if that code already exists. `replace_course` (`PUT`) is designed to create a course or completely overwrite an existing one, so overwriting is allowed and never returns `409`.
4. **Where are the courses stored, and what happens to them when the service stops?**
   They are stored in the in-memory Python dictionary `courses: dict[str, Course] = {}` inside the running server process's RAM. When the service stops, all stored courses are lost.

---

## Experiment 1 · Explore the API in the Browser

- **Status codes received in `/docs`:**
  1. `POST /courses` (create 3 courses): **`201 Created`** (for each course)
  2. `GET /courses` (list courses): **`200 OK`**; `GET /courses/{code}` for an existing course: **`200 OK`**; for a non-existent course: **`404 Not Found`**
  3. `PUT /courses/{code}` (update capacity): **`200 OK`**
  4. `POST /courses` with `"credits": "two"` and `"capacity": 0`: **`422 Unprocessable Entity`**
  5. `DELETE /courses/{code}`: **`204 No Content`**; reading it again with `GET`: **`404 Not Found`**
- **In step 4, who rejected the invalid data and which line made that happen?**
  **Pydantic** rejected the invalid data automatically before `create_course` ever executed, because of the `Course(BaseModel)` field constraints (`credits: int = Field(ge=1, le=6, ...)` and `capacity: int = Field(ge=1, ...)`) used in `def create_course(course: Course)`.

---

## Experiment 2 · Call the API from a Client (`try_api.py`)

### Output

```text
POST   /courses                   -> 201 {"code":"BSWE4321","title":"Distributed Software Systems","credits":2,"capacity":40}
GET    /courses/BSWE4321          -> 200 {"code":"BSWE4321","title":"Distributed Software Systems","credits":2,"capacity":40}
GET    /courses/XYZ999            -> 404 {"detail":"Course XYZ999 not found"}
PUT    /courses/BSWE4321 (cap 45) -> 200 {"code":"BSWE4321","title":"Distributed Software Systems","credits":2,"capacity":45}
GET    /courses                   -> 200 [{"code":"BSWE4321","title":"Distributed Software Systems","credits":2,"capacity":45}]
POST   /courses (invalid data)    -> 422 {"detail":[{"type":"int_parsing","loc":["body","credits"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"two"},{"type":"greater_than_equal","loc":["body","capacity"],"msg":"Input should be greater than or equal to 1","input":0,"ctx":{"ge":1}}]}
DELETE /courses/BSWE4321          -> 204 (no body)
GET    /courses/BSWE4321          -> 404 {"detail":"Course BSWE4321 not found"}
```

- **Comparison with Experiment 1:**
  Yes, the Python client (`httpx`) and the browser (`/docs`) received the exact same status codes and JSON bodies for every operation, because both communicate with the same FastAPI REST endpoints over HTTP using the same uniform interface.

---

## Experiment 3 · Which Operations Are Idempotent?

### Output (`repeat.py`)

```text
POST attempt 1: status 201
POST attempt 2: status 409
Courses now on the server: ['BSWE4123']

PUT attempt 1: status 200
PUT attempt 2: status 200
Courses now on the server: ['BSWE4123']

DELETE attempt 1: status 204
DELETE attempt 2: status 404
Courses now on the server: []
```

### Summary Table

| Method | 1st status | 2nd status | Server state changed by the 2nd call? |
| :--- | :---: | :---: | :--- |
| `POST` | 201 | 409 | No (rejected as duplicate because client supplied the course code) |
| `PUT` | 200 | 200 | No (overwrites with the identical course) |
| `DELETE` | 204 | 404 | No (course remains absent) |

- **Which methods are idempotent here?**
  **`PUT`** and **`DELETE`** are idempotent by design: sending the same `PUT` or `DELETE` twice leaves the server in the exact same state as sending it once (even though `DELETE`'s status code changes from `204` to `404`, the server state—course removed—does not change). In this specific service, the 2nd `POST` also left the state unchanged only because the client specifies `code` and the server rejects duplicates with `409`.
- **If the server generated a new id for every `POST`, what would two identical `POST`s do, and why is that dangerous for a payment?**
  Two identical `POST`s would create **two separate resources** with two different IDs instead of detecting a duplicate. For a payment service, if the network drops the reply after the first `POST /payments` and the client retries the request, the server would process the payment twice and **charge the customer twice**.

---

## Experiment 4 · Where Does the State Live?

- **What did port `8001` answer, and what was left on port `8000` after the restart?**
  Port `8001` answered `[]` (empty list; or `404` when requesting `BSWE4123`), because it has its own separate in-memory dictionary and cannot see courses created on port `8000`. After stopping port `8000` with `Ctrl+C` and restarting it, nothing was left (`[]`) because all data in RAM was lost on shutdown.
- **Why can two copies not share the work, and what is missing compared with the three-tier architecture?**
  Even though the service stores no client session state, it still holds **application state** (`courses` and `enrollments`) inside each process's private memory instead of an external shared store. Compared with the three-tier architecture, the **Data Tier** (a shared database or store such as SQL or Redis) is missing.

---

## Challenge · Enrollments in `/docs`

Extended `courses_service.py` with `POST /courses/{code}/enrollments`, `GET /courses/{code}/enrollments`, and `DELETE /courses/{code}/enrollments/{student_id}`, enforcing `404` for missing courses/students and `409` for duplicate enrollments or full course capacity.

![Enrollment endpoints in /docs](docs_enrollments.png)