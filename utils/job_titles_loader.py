import csv

JOB_TITLES = None

def load_job_titles(path="data/job_titles.csv"):

    global JOB_TITLES

    if JOB_TITLES:
        return JOB_TITLES

    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        JOB_TITLES = [
            (row.get("job_title") or "").strip().lower()
            for row in reader
            if (row.get("job_title") or "").strip()
        ]

    return JOB_TITLES
