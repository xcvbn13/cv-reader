import re
import dateparser
import numpy as np

from datetime import datetime
from rapidfuzz import process, fuzz
from utils.month_loader import load_months
from utils.job_titles_loader import load_job_titles
from utils.json_loader import load_json
from utils.split_line import split_lines

from utils.all_minilm_loader import AllMiniLMService


YEAR_PATTERN = re.compile(r"\b(19\d{2}|20\d{2})\b")

RANGE_SEPARATORS = re.compile(
    r"(?:-|–|to|until|sampai)",
    re.IGNORECASE
)

NOW_WORDS = ["now", "present", "current", "sekarang", "saat ini"]

MONTH_VARIANTS = load_months()

JOB_TITLES = load_job_titles()

EDU_KEYWORDS_ALL = list(load_json("data/edu_synonyms.json").keys())


def detect_month(token):

    tokens = list(MONTH_VARIANTS.keys())

    match = process.extractOne(
        token.lower(),
        tokens,
        scorer=fuzz.ratio
    )

    if match and match[1] > 85:
        return MONTH_VARIANTS[match[0]]

    return None


def tokenize(text):

    text = text.lower().replace("–", "-")

    tokens = re.findall(
        r"[a-zA-Z]+|\d{4}|now|present|current|sekarang|saat|ini|-|to|until|sampai",
        text
    )

    return tokens


def detect_date_objects(tokens):

    results = []

    i = 0

    while i < len(tokens):

        month = detect_month(tokens[i])

        # month - month year
        if (
            month
            and i+3 < len(tokens)
            and tokens[i+1] == "-"
        ):

            month2 = detect_month(tokens[i+2])

            if month2 and YEAR_PATTERN.match(tokens[i+3]):

                year = int(tokens[i+3])

                results.append({
                    "type": "month_year",
                    "month": month,
                    "year": year,
                    "index": i,
                    "text": f"{tokens[i]} {year}"
                })

                results.append({
                    "type": "month_year",
                    "month": month2,
                    "year": year,
                    "index": i+2,
                    "text": f"{tokens[i+2]} {year}"
                })

                i += 4
                continue

        # month + year
        if month and i+1 < len(tokens):

            if YEAR_PATTERN.match(tokens[i+1]):

                results.append({
                    "type": "month_year",
                    "month": month,
                    "year": int(tokens[i+1]),
                    "index": i,
                    "text": f"{tokens[i]} {tokens[i+1]}"
                })

                i += 2
                continue

        # year
        if YEAR_PATTERN.match(tokens[i]):

            results.append({
                "type": "year",
                "year": int(tokens[i]),
                "index": i,
                "text": tokens[i]
            })

        # NOW / PRESENT
        if tokens[i] in NOW_WORDS:

            results.append({
                "type": "current",
                "value": "now",
                "index": i,
                "text": tokens[i]
            })

        i += 1

    return results


def build_date_ranges(dates, tokens):

    ranges = []

    for i in range(len(dates) - 1):

        d1 = dates[i]
        d2 = dates[i+1]

        between_tokens = tokens[d1["index"]+1 : d2["index"]]

        # cek apakah ada separator
        if any(RANGE_SEPARATORS.fullmatch(t) for t in between_tokens):

            ranges.append({
                "start": d1,
                "end": d2,
                "text": f"{d1['text']} - {d2['text']}"
            })

        # month/year → now
        if (
            d1["index"] + 2 < len(tokens)
            and RANGE_SEPARATORS.fullmatch(tokens[d1["index"]+1])
            and tokens[d1["index"]+2] in NOW_WORDS
        ):

            ranges.append({
                "start": d1,
                "end": {"value": "now"},
                "text": f"{d1['text']} - now"
            })

    return ranges


def detect_date_ranges(text):

    tokens = tokenize(text)

    date_objects = detect_date_objects(tokens)

    ranges = build_date_ranges(date_objects, tokens)

    return ranges


def normalize_date(date_obj):

    if "value" in date_obj and date_obj["value"] == "now":

        now = datetime.now()

        return now.year, now.month

    return (
        date_obj.get("year"),
        date_obj.get("month", 1)
    )


def compute_duration(start, end):

    sy, sm = normalize_date(start)
    ey, em = normalize_date(end)

    months = (ey - sy) * 12 + (em - sm)

    return {
        "duration_months": months,
        "duration_years": round(months / 12, 2)
    }


def format_ranges(ranges):

    formatted = []

    for r in ranges:

        start_y, start_m = normalize_date(r["start"])
        end_y, end_m = normalize_date(r["end"])

        duration = compute_duration(r["start"], r["end"])

        formatted.append({
            "start": f"{start_y}-{start_m:02d}",
            "end": f"{end_y}-{end_m:02d}",
            "text": r["text"],
            "duration_months": duration["duration_months"],
            "duration_years": duration["duration_years"],
            "line_index": r["line_index"],
            "line_text": r["line_text"]
        })

    return formatted


def detect_date_ranges_experience(text):

    lines = split_lines(text)

    results = []

    for idx, line in enumerate(lines):

        # Skip lines identified as education lines
        if is_education_line(line):
            continue

        ranges = detect_date_ranges(line)

        for r in ranges:

            r["line_index"] = idx
            r["line_text"] = line

            results.append(r)

    return results

def is_education_line(text, threshold=0.41):

    text = text.lower()

    text_embedding = AllMiniLMService.encode(text)
    edu_embedding = AllMiniLMService.encode(EDU_KEYWORDS_ALL)

    scores = np.dot(edu_embedding, text_embedding)

    scores = scores.max()

    return scores > threshold  # Return a single boolean value

def detect_job_title(text, threshold=85):

    match = process.extractOne(
        text.lower(),
        JOB_TITLES,
        scorer=fuzz.WRatio
    )

    if match and match[1] >= threshold:
        return {
            "title": match[0],
            "score": match[1]
        }

    return None

def find_job_title_context(lines, line_index, max_search=4):

    if is_education_line(lines[line_index]):
        return None

    # cek line yang sama
    result = detect_job_title(lines[line_index])
    if result:
        return {
            "position": result["title"],
            "source": "same_line",
            "line_index": line_index
        }

    # cek line atas
    for i in range(1, max_search + 1):

        idx = line_index - i

        if idx < 0:
            break

        # STOP jika ketemu education
        if is_education_line(lines[idx]):
            return None

        result = detect_job_title(lines[idx])

        if result:
            return {
                "position": result["title"],
                "source": f"line_above_{i}",
                "line_index": idx
            }

    # cek line bawah
    for i in range(1, max_search + 1):

        idx = line_index + i

        if idx >= len(lines):
            break

        # STOP jika ketemu education
        if is_education_line(lines[idx]):
            return None

        result = detect_job_title(lines[idx])

        if result:
            return {
                "position": result["title"],
                "source": f"line_below_{i}",
                "line_index": idx
            }

    return None