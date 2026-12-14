# makes a csv file of exams for schedule-batch
# usage: python make_exams.py 34 exams.csv

import random
import sys

count = int(sys.argv[1])
path = sys.argv[2]

rooms = {"A101": 40, "A102": 40, "B201": 80, "B202": 80, "C301": 120, "L001": 200}
days = ["2027-01-10", "2027-01-11", "2027-01-12", "2027-01-13", "2027-01-14", "2027-01-15"]

# every exam gets a different room / day / slot
places = [(d, s, r) for d in days for s in (1, 2, 3, 4) for r in rooms]
random.seed(5)
random.shuffle(places)

ids = {"BSWE4999-FIN", "ITSE4998-FIN"}   # kept for the two wrong exams at the end
lines = []
while len(lines) < count - 2:
    exam_id = random.choice(["BSWE", "ITSE", "COMP"]) + str(random.randint(1000, 4999)) + random.choice(["-MID", "-FIN"])
    if exam_id in ids:
        continue
    ids.add(exam_id)
    day, slot, room = places[len(lines)]
    lines.append(f"{exam_id},{day},{slot},{room},{random.randint(20, rooms[room])}")

# two wrong exams to see rejected ones
lines.append("BSWE4999-FIN,2027-01-16,1,A101,65")   # A101 has only 40 seats
lines.append("ITSE4998-FIN,2027-02-30,2,B201,50")   # no 30 February

with open(path, "w") as f:
    f.write("# exam_id,date,slot,room,students\n")
    f.write("\n".join(lines) + "\n")
print("wrote", count, "exams to", path)
