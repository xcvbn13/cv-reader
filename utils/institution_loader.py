import csv

INSTITUTIONS = None


def load_institutions(path="data/institutions_list.csv"):
    global INSTITUTIONS

    if INSTITUTIONS is not None:
        return INSTITUTIONS

    institutions = []
    seen = set()

    with open(path, "r", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            value = (row.get("institution") or "").strip().lower()
            if not value or value in seen:
                continue

            seen.add(value)
            institutions.append(value)

    INSTITUTIONS = institutions
    return INSTITUTIONS
