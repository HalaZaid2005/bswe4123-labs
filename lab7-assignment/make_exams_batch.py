"""Generate 32 exams in CSV for 'exams.py schedule-batch'."""
from datetime import date, timedelta

courses = ["BSWE4321", "BSWE4123", "BSWE3311", "BSWE3420", "BSWE2210"]
slots = [(8, 10), (10, 12), (12, 14), (14, 16)]
capacities = [18, 35, 60]

with open("exams.csv", "w", encoding="utf-8") as f:
    f.write("# id,course_code,day,start_hour,end_hour,students\n")
    for i in range(32):
        eid = f"EX{100 + i:03d}"
        c = courses[i % len(courses)]
        d = (date.today() + timedelta(days=2 + (i // 4))).isoformat()
        sh, eh = slots[i % 4]
        st = capacities[i % 3]
        f.write(f"{eid},{c},{d},{sh},{eh},{st}\n")

print("Created exams.csv with 32 exams.")