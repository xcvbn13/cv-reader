import csv

MAJORS = None


def load_majors(path="data/majors_list.csv"):
    global MAJORS

    if MAJORS is not None:
        return MAJORS

    majors = []
    seen = set()

    with open(path, "r", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            major = (row.get("major") or "").strip().lower()
            if not major or major in seen:
                continue

            seen.add(major)
            majors.append(major)

    MAJORS = majors
    return MAJORS
