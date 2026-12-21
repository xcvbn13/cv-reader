import re
import numpy as np
from functools import lru_cache

from datetime import datetime
from rapidfuzz import process, fuzz
from services.reference_data_service import get_reference_values
from utils.month_loader import load_months
from utils.job_context_loader import JobContextLoader
from utils.edu_context_loader import EduContextLoader
from utils.json_loader import load_json


YEAR_PATTERN = re.compile(r"\b(19\d{2}|20\d{2})\b")

RANGE_SEPARATORS = re.compile(
    r"(?:-|–|to|until|sampai)",
    re.IGNORECASE
)

NOW_WORDS = ["now", "present", "current", "sekarang", "saat ini"]

MONTH_VARIANTS = load_months()
MONTH_NAME_PATTERN = "|".join(
    sorted((re.escape(token) for token in MONTH_VARIANTS), key=len, reverse=True)
)

JOB_LEVEL_CONFIG = load_json("data/job_levels.json")
JOB_LEVEL_PRIORITY = JOB_LEVEL_CONFIG.get("priority", ["intern", "junior", "mid", "senior", "lead"])
JOB_LEVEL_ALIASES = JOB_LEVEL_CONFIG.get("aliases", {})

EDU_KEYWORDS_ALL = list(load_json("data/edu_synonyms.json").keys())
EDU_KEYWORDS_NORMALIZED = [k.lower().strip() for k in EDU_KEYWORDS_ALL if k and k.strip()]

COMMON_BULLET_VERBS = {
    "developed", "designed", "designing", "creating", "created", "writing",
    "operating", "ensuring", "implemented", "implementing", "applied",
    "integrating", "testing", "assessing", "managed", "managing", "supporting"
}

COMPANY_MARKERS = {
    "pt", "cv", "inc", "inc.", "llc", "ltd", "ltd.", "corp", "corp.",
    "corporation", "company", "co", "co.", "tbk", "pte", "plc", "gmbh",
    "sdn", "bhd", "limited", "incorporated"
}

EDUCATION_CONTEXT_MARKERS = {
    "education", "certification", "certificate", "academic",
    "university", "universitas", "institute", "institut", "college",
    "school", "sekolah", "academy", "polytechnic", "politeknik", "faculty", "jurusan"
}

EDUCATION_KEYWORDS_MERGED = sorted(set(EDU_KEYWORDS_NORMALIZED) | EDUCATION_CONTEXT_MARKERS)

INSTITUTION_MARKERS = {
    "university", "universitas", "institute", "institut", "college",
    "school", "sekolah", "academy", "polytechnic", "politeknik", "faculty"
}

EXPERIENCE_SECTION_MARKERS = {
    "experience", "experiences", "work experience", "work experiences",
    "professional experience", "professional experiences",
    "early professional experience", "other experience",
    "employment", "career", "pengalaman", "pengalaman kerja",
}

EXPERIENCE_SECTION_BREAK_MARKERS = {
    "education", "skills", "technical skills", "projects", "project",
    "project experience", "project experiences", "project/jobs record",
    "project jobs record", "certifications", "certification",
    "publications", "publication", "organizations", "organization",
    "competitions", "awards", "achievements", "languages",
    "areas of expertise", "technical proficiencies", "summary", "profile",
    "training & certification", "membership", "pendidikan", "kompetisi",
    "organisasi", "kemampuan",
}

EDUCATION_SECTION_MARKERS = {
    "education", "educations", "certification", "certifications", "academic"
}

EMPLOYMENT_MARKERS = {
    "contract", "intern", "internship", "freelance", "full-time", "part-time",
    "temporary", "permanent", "staff", "employee", "consultant", "lead", "senior"
}

SINGLE_WORD_TITLE_MIN_SCORE = 90.0

EMPLOYMENT_STATUS_ALIASES = {
    "contract": "contract",
    "kontrak": "contract",
    "internship": "internship",
    "intern": "internship",
    "magang": "internship",
    "freelance": "freelance",
    "part-time": "part-time",
    "full-time": "full-time",
    "permanent": "permanent",
}


@lru_cache(maxsize=1)
def _get_job_titles_reference():
    try:
        payload = get_reference_values("job_titles")
        values = payload.get("values") or []
        return [v.strip().lower() for v in values if isinstance(v, str) and v.strip()]
    except Exception:
        return []


def _get_max_job_title_words(job_titles):
    return max((len(title.split()) for title in job_titles), default=1)


@lru_cache(maxsize=1)
def _get_companies_reference():
    try:
        payload = get_reference_values("companies")
        values = payload.get("values") or []
        cleaned = []

        for value in values:
            if not isinstance(value, str):
                continue
            normalized = value.strip().lower()
            if normalized:
                cleaned.append(normalized)

        return cleaned
    except Exception:
        return []


@lru_cache(maxsize=1)
def _get_location_hint_tokens():
    try:
        payload = get_reference_values("locations")
        values = payload.get("values") or []
        token_set = set()

        for value in values:
            if isinstance(value, dict):
                city = (value.get("city") or "").strip().lower()
                province = (value.get("province") or "").strip().lower()
                if city:
                    token_set.update(token for token in re.findall(r"[a-z0-9]+", city) if token)
                if province:
                    token_set.update(token for token in re.findall(r"[a-z0-9]+", province) if token)
                continue

            if isinstance(value, str):
                token_set.update(token for token in re.findall(r"[a-z0-9]+", value.lower()) if token)

        return token_set
    except Exception:
        return set()


@lru_cache(maxsize=1)
def _get_location_records():
    try:
        payload = get_reference_values("locations")
        values = payload.get("values") or []
        records = []
        seen = set()

        for value in values:
            city = ""
            province = ""

            if isinstance(value, dict):
                city = (value.get("city") or "").strip()
                province = (value.get("province") or "").strip()
            elif isinstance(value, str) and "," in value:
                city_part, province_part = [part.strip() for part in value.split(",", 1)]
                city = city_part
                province = province_part

            if not city or not province:
                continue

            dedupe_key = (city.lower(), province.lower())
            if dedupe_key in seen:
                continue

            seen.add(dedupe_key)
            records.append({
                "city": city,
                "province": province,
            })

        return records
    except Exception:
        return []


def _has_boundary_phrase(text, phrase):
    cleaned_text = (text or "").lower()
    cleaned_phrase = (phrase or "").lower().strip()
    if not cleaned_text or not cleaned_phrase:
        return False

    pattern = rf"(?<![a-z0-9]){re.escape(cleaned_phrase)}(?![a-z0-9])"
    return re.search(pattern, cleaned_text) is not None


def _strip_trailing_date_fragment(text):
    cleaned = (text or "").strip()
    if not cleaned:
        return cleaned

    month_tokens = [re.escape(k.lower()) for k in MONTH_VARIANTS.keys() if isinstance(k, str) and k.strip()]
    month_tokens.sort(key=len, reverse=True)

    if month_tokens:
        month_pattern = "|".join(month_tokens)
        date_pattern = re.compile(
            rf"\b(?:{month_pattern})\b\s*\d{{4}}|\b(?:19\d{{2}}|20\d{{2}})\b|\b(?:now|present|current|sekarang|saat ini)\b",
            re.IGNORECASE,
        )
        match = date_pattern.search(cleaned)
        if match:
            cleaned = cleaned[:match.start()].strip(" ,-/")

    return cleaned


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
            and not (d2.get("type") == "current" and d2.get("value") == "now")
        ):

            ranges.append({
                "start": d1,
                "end": {"value": "now"},
                "text": f"{d1['text']} - now"
            })

    if not ranges and len(dates) == 1 and dates[0].get("type") == "year" and len(tokens) <= 4:
        ranges.append({
            "start": dates[0],
            "end": None,
            "text": dates[0]["text"],
        })

    return ranges


def _deduplicate_experience_results(results):

    deduped = {}

    for item in results:
        start_norm = normalize_date(item["start"])
        end_norm = normalize_date(item["end"])

        key = (
            item.get("job_title_line_index"),
            (item.get("job_title_line_text") or "").strip().lower(),
            (item.get("job_title") or "").strip().lower(),
            start_norm,
            end_norm,
        )

        current_score = (
            len(item.get("start") or {})
            + len(item.get("end") or {})
            + (1 if "debug" in item else 0)
        )

        prev = deduped.get(key)
        if not prev:
            deduped[key] = item
            continue

        prev_score = (
            len(prev.get("start") or {})
            + len(prev.get("end") or {})
            + (1 if "debug" in prev else 0)
        )

        if current_score > prev_score:
            deduped[key] = item

    hidden_fields = {
        "text",
        "line_index",
        "line_text",
        "job_title",
        "job_title_score",
        "job_title_match_type",
        "job_title_line_index",
        "job_title_line_text",
        "job_title_level",
    }

    sorted_items = sorted(
        deduped.values(),
        key=lambda x: (x.get("line_index", -1), x.get("job_title_line_index", -1)),
    )

    return [{k: v for k, v in item.items() if k not in hidden_fields} for item in sorted_items]


def detect_date_ranges(text):

    if re.search(r"\bmasih\s+(?:terus\s+)?berlanjut\b", text or "", flags=re.IGNORECASE):
        return [{
            "start": {"type": "current", "value": "now", "text": "masih terus berlanjut"},
            "end": None,
            "text": "masih terus berlanjut",
        }]

    tokens = tokenize(text)

    date_objects = detect_date_objects(tokens)

    ranges = build_date_ranges(date_objects, tokens)

    return ranges


def normalize_date(date_obj):

    if not date_obj:
        return None, None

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

def is_education_line(text, threshold=0.41):

    text = (text or "").lower().strip()

    if not text:
        return False
    
    return EduContextLoader.is_relevant(text, threshold=threshold)

def _build_full_text_and_offsets(lines):

    full_text = "\n".join(lines)
    line_offsets = []
    offset = 0

    for line in lines:
        line_offsets.append(offset)
        offset += len(line) + 1

    return full_text, line_offsets


def _extract_word_tokens_with_positions(text):

    tokens = []
    start = None

    for idx, ch in enumerate(text):
        is_word_char = ch.isalnum() or ch in "+/#&.-"

        if is_word_char and start is None:
            start = idx
        elif not is_word_char and start is not None:
            token = text[start:idx].strip("-./")
            if token:
                tokens.append((token.lower(), start, idx))
            start = None

    if start is not None:
        token = text[start:].strip("-./")
        if token:
            tokens.append((token.lower(), start, len(text)))

    return tokens


def _is_bullet_or_action_line(text):

    cleaned = (text or "").strip().lower()
    if not cleaned:
        return True

    if cleaned[0] in {"-", "•", "*"}:
        return True

    first_word = cleaned.split(" ", 1)[0]
    return first_word in COMMON_BULLET_VERBS


def _is_noise_artifact_line(text):

    cleaned = (text or "").lower().strip()
    if not cleaned:
        return False

    return cleaned.startswith("cid:") or " cid:" in cleaned


def _company_marker_score(text):

    tokens = _extract_word_tokens_with_positions((text or "").lower())
    if not tokens:
        return 0.0

    marker_count = 0

    for token, _, _ in tokens:
        if token in COMPANY_MARKERS:
            marker_count += 1

    return float(min(marker_count, 2) * 6)


def _education_marker_score(text):

    text_tokens = [t[0] for t in _extract_word_tokens_with_positions((text or "").lower())]
    if not text_tokens:
        return 0.0

    marker_count = 0

    for keyword in EDUCATION_KEYWORDS_MERGED:
        key_tokens = [t[0] for t in _extract_word_tokens_with_positions(keyword)]
        if not key_tokens:
            continue
        if _contains_phrase_tokens(text_tokens, key_tokens):
            marker_count += 1

    return float(min(marker_count, 4) * 8)


def _section_bias(lines, line_index, window=3):

    start_idx = max(0, line_index - window)
    end_idx = min(len(lines) - 1, line_index + window)

    exp_score = 0
    edu_score = 0

    for idx in range(start_idx, end_idx + 1):
        text = (lines[idx] or "").lower()

        for marker in EXPERIENCE_SECTION_MARKERS:
            if marker in text:
                exp_score += 1

        for marker in EDUCATION_SECTION_MARKERS:
            if marker in text:
                edu_score += 1

    return exp_score, edu_score


def _employment_marker_score(text):

    tokens = _extract_word_tokens_with_positions((text or "").lower())
    if not tokens:
        return 0.0

    marker_count = 0

    for token, _, _ in tokens:
        if token in EMPLOYMENT_MARKERS:
            marker_count += 1

    return float(min(marker_count, 2) * 6)


def _contains_edu_synonym_keyword(text):

    text_lower = (text or "").lower()
    text_tokens = [t[0] for t in _extract_word_tokens_with_positions(text_lower)]
    if not text_tokens:
        return False

    token_set = set(text_tokens)

    has_year = bool(YEAR_PATTERN.search(text_lower))
    has_institution_marker = any(marker in token_set for marker in INSTITUTION_MARKERS)
    if has_year and has_institution_marker:
        return True

    for keyword in EDUCATION_KEYWORDS_MERGED:
        key_tokens = [t[0] for t in _extract_word_tokens_with_positions(keyword)]
        if not key_tokens:
            continue

        if len(key_tokens) == 1:
            if key_tokens[0] in token_set:
                return True
            continue

        max_start = len(text_tokens) - len(key_tokens) + 1
        for i in range(max_start):
            if text_tokens[i:i + len(key_tokens)] == key_tokens:
                return True

    return False


def _narrative_line_penalty(line_text, tokens):

    text = (line_text or "").lower().strip()
    if not text:
        return 0.0

    token_count = len(tokens)
    company_score = _company_marker_score(text)
    employment_score = _employment_marker_score(text)

    if token_count >= 8 and company_score == 0 and employment_score == 0:
        return 14.0

    return 0.0


def _contains_phrase_tokens(text_tokens, phrase_tokens):

    if not phrase_tokens or len(phrase_tokens) > len(text_tokens):
        return False

    max_start = len(text_tokens) - len(phrase_tokens) + 1
    for i in range(max_start):
        if text_tokens[i:i + len(phrase_tokens)] == phrase_tokens:
            return True

    return False


def _extract_job_level(text):

    text_tokens = [t[0] for t in _extract_word_tokens_with_positions((text or "").lower())]
    if not text_tokens:
        return None

    for level in JOB_LEVEL_PRIORITY:
        aliases = JOB_LEVEL_ALIASES.get(level, [])
        for alias in aliases:
            alias_tokens = [t[0] for t in _extract_word_tokens_with_positions(alias)]
            if _contains_phrase_tokens(text_tokens, alias_tokens):
                return {
                    "level": level,
                    "alias": alias
                }

    return None


def detect_job_titles_in_text(lines, threshold=85):

    if not lines:
        return []

    job_titles = _get_job_titles_reference()
    if not job_titles:
        return []

    max_job_title_words = _get_max_job_title_words(job_titles)
    full_text, line_offsets = _build_full_text_and_offsets(lines)
    best_per_line = {}

    for line_index, line in enumerate(lines):

        tokens = _extract_word_tokens_with_positions(line)
        if not tokens:
            continue

        line_base_offset = line_offsets[line_index]
        line_penalty = 0.0
        line_has_date_range = bool(detect_date_ranges(line))

        if _is_bullet_or_action_line(line):
            line_penalty = 12.0

        if _is_noise_artifact_line(line):
            line_penalty += 24.0

        if not line_has_date_range:
            line_penalty += _narrative_line_penalty(line, tokens)

        best_candidate = None
        max_span = min(max_job_title_words, len(tokens))

        for start_idx in range(len(tokens)):

            span_limit = min(max_span, len(tokens) - start_idx)

            for span in range(1, span_limit + 1):

                end_idx = start_idx + span - 1
                phrase = " ".join(t[0] for t in tokens[start_idx:start_idx + span])

                match = process.extractOne(
                    phrase,
                    job_titles,
                    scorer=fuzz.ratio,
                    score_cutoff=threshold
                )

                if not match:
                    continue

                best_title, best_score, _ = match

                if len(best_title.split()) == 1 and float(best_score) < SINGLE_WORD_TITLE_MIN_SCORE:
                    continue

                adjusted_score = float(best_score) - line_penalty

                if adjusted_score < threshold:
                    continue

                char_start = line_base_offset + tokens[start_idx][1]
                char_end = line_base_offset + tokens[end_idx][2]

                candidate = {
                    "title": best_title,
                    "score": adjusted_score,
                    "raw_score": float(best_score),
                    "match_type": "fuzzy_full_text",
                    "line_index": line_index,
                    "char_start": char_start,
                    "char_end": char_end,
                    "matched_text": full_text[char_start:char_end],
                    "matched_word_count": span
                }

                if (
                    not best_candidate
                    or candidate["score"] > best_candidate["score"]
                    or (
                        candidate["score"] == best_candidate["score"]
                        and candidate["matched_word_count"] > best_candidate["matched_word_count"]
                    )
                ):
                    best_candidate = candidate

        if best_candidate:
            best_per_line[line_index] = best_candidate

    return sorted(best_per_line.values(), key=lambda x: x["line_index"])


def _collect_date_ranges_by_line(lines):

    date_ranges = []

    for idx, line in enumerate(lines):
        ranges = detect_date_ranges(line)
        if not ranges:
            continue

        is_single_year = len(ranges) == 1 and ranges[0].get("end") is None
        if is_single_year:
            adjacent_has_range = False
            for neighbor in (idx - 1, idx + 1):
                if 0 <= neighbor < len(lines):
                    neighbor_ranges = detect_date_ranges(lines[neighbor])
                    if any(r.get("end") is not None for r in neighbor_ranges):
                        adjacent_has_range = True
                        break
            if adjacent_has_range:
                continue

        date_ranges.append((idx, ranges))

    return date_ranges


def _select_best_job_candidate_for_date_line(
    lines,
    job_candidates,
    date_line_idx,
    window_before=3,
    window_after=3,
    block_start_idx=None,
    block_end_idx=None
):

    start_idx = max(0, date_line_idx - window_before)
    end_idx = min(len(lines) - 1, date_line_idx + window_after)

    best = None
    best_rank = float("-inf")
    date_line_company_score = _company_marker_score(lines[date_line_idx])

    has_candidate_above = any(
        (c["line_index"] < date_line_idx)
        and (c["line_index"] >= start_idx)
        and (c["line_index"] <= end_idx)
        and (block_start_idx is None or c["line_index"] >= block_start_idx)
        and (block_end_idx is None or c["line_index"] <= block_end_idx)
        for c in job_candidates
    )

    for candidate in job_candidates:
        idx = candidate["line_index"]

        if idx < start_idx or idx > end_idx:
            continue

        if block_start_idx is not None and idx < block_start_idx:
            continue

        if block_end_idx is not None and idx > block_end_idx:
            continue

        line_text = lines[idx]

        line_is_edu = is_education_line(line_text)
        line_is_job = JobContextLoader.is_relevant(line_text, threshold=0.45)

        if line_is_edu and not line_is_job and abs(idx - date_line_idx) > 1:
            continue

        distance = abs(idx - date_line_idx)
        distance_penalty = distance * 12.0
        same_line_bonus = 20.0 if idx == date_line_idx else 0.0
        previous_line_bonus = 8.0 if idx == (date_line_idx - 1) else 0.0
        below_date_penalty = 5.0 if (idx > date_line_idx and has_candidate_above) else 0.0
        title_at_start_bonus = 6.0 if line_text.strip().lower().startswith(candidate["matched_text"].lower()) else 0.0
        company_score = _company_marker_score(line_text)
        if idx != date_line_idx:
            company_score = max(company_score, date_line_company_score)

        context_bonus = 12.0 if line_is_job else 0.0
        education_penalty = 18.0 if line_is_edu and not line_is_job else 0.0

        rank = (
            candidate["score"]
            - distance_penalty
            + same_line_bonus
            + previous_line_bonus
            + title_at_start_bonus
            + company_score
            + context_bonus
            - education_penalty
            - below_date_penalty
        )

        if rank > best_rank:
            best_rank = rank
            best = candidate

    if best:
        return best

    for candidate in job_candidates:
        idx = candidate["line_index"]
        if abs(idx - date_line_idx) <= 1:
            return candidate

    return best


def find_date_range_context(lines, line_index, window_before=2, window_after=2):

    same_line_ranges = detect_date_ranges(lines[line_index])
    if same_line_ranges:
        return line_index, same_line_ranges

    start_idx = max(0, line_index - window_before)
    end_idx = min(len(lines) - 1, line_index + window_after)

    best_idx = None
    best_ranges = None
    best_distance = float("inf")

    for idx in range(start_idx, end_idx + 1):

        if idx == line_index:
            continue

        ranges = detect_date_ranges(lines[idx])
        if not ranges:
            continue

        distance = abs(idx - line_index)
        if distance < best_distance:
            best_distance = distance
            best_idx = idx
            best_ranges = ranges

    if best_idx is None:
        return None, []

    return best_idx, best_ranges

def extract_experience_context(
    lines,
    window_before=3,
    window_after=3,
    strong_same_line_raw_score_threshold=88.0
):

    def _extract_employment_status(text):
        tokens = [t[0] for t in _extract_word_tokens_with_positions((text or "").lower())]
        for token in tokens:
            if token in EMPLOYMENT_STATUS_ALIASES:
                return EMPLOYMENT_STATUS_ALIASES[token]
        return None

    def _extract_company(text, position):
        if not text:
            return None

        working = (text or "").strip()

        working = re.sub(r"\b(?:19|20)\d{2}\b", " ", working)
        working = re.sub(rf"\b(?:{MONTH_NAME_PATTERN})\b", " ", working, flags=re.IGNORECASE)
        working = re.sub(r"\bmasih\s+(?:terus\s+)?berlanjut\b", " ", working, flags=re.IGNORECASE)
        working = re.sub(
            r"\b(?:to|until|till|sampai|present|now|current|sekarang|saat ini)\b",
            " ",
            working,
            flags=re.IGNORECASE,
        )
        working = re.sub(r"\s*[-\u2013\u2014]\s*", " ", working)

        if position:
            working = re.sub(re.escape(position), " ", working, flags=re.IGNORECASE)

        for alias in EMPLOYMENT_STATUS_ALIASES:
            working = re.sub(rf"\b{re.escape(alias)}\b", " ", working, flags=re.IGNORECASE)

        working = re.sub(r"\s+", " ", working).strip(" ,-/|")

        company_refs = _get_companies_reference()
        if company_refs and working:
            working_compact = re.sub(r"[^a-z0-9]+", " ", working.lower()).strip()
            exact_matches = [
                ref for ref in company_refs
                if _has_boundary_phrase(
                    working_compact,
                    re.sub(r"[^a-z0-9]+", " ", ref.lower()).strip(),
                )
            ]
            if exact_matches:
                return max(exact_matches, key=len)

            fuzzy_match = process.extractOne(
                working_compact,
                [re.sub(r"[^a-z0-9]+", " ", ref.lower()).strip() for ref in company_refs],
                scorer=fuzz.ratio,
                score_cutoff=92,
            )
            if fuzzy_match:
                return company_refs[fuzzy_match[2]]

        parts = [part.strip() for part in working.split(",") if part.strip()]
        if len(parts) > 1:
            tail_tokens = set(re.findall(r"[a-z0-9]+", " ".join(parts[1:]).lower()))
            location_tokens = _get_location_hint_tokens() | {"indonesia"}
            if tail_tokens & location_tokens:
                working = parts[0]

        if not working:
            return None

        # Prefer token spans after common company markers.
        tokens = [t[0] for t in _extract_word_tokens_with_positions(working)]
        if not tokens:
            return None

        marker_positions = [idx for idx, token in enumerate(tokens) if token in COMPANY_MARKERS]
        if marker_positions:
            start_idx = marker_positions[0]
            company_tokens = tokens[start_idx:start_idx + 8]
            return " ".join(company_tokens).strip() or None

        # Fallback: remaining text before explicit separators.
        parts = [part.strip() for part in re.split(r"[|/]", working) if part.strip()]
        if parts:
            return parts[0]

        return working or None

    def _find_company(lines, date_idx, title_idx, position, block_start, next_boundary, job_title_indexes):
        location_tokens = _get_location_hint_tokens() | {"indonesia"}
        location_only_tokens = _get_location_hint_tokens()
        company_refs = {
            re.sub(r"[^a-z0-9]+", " ", ref.lower()).strip()
            for ref in _get_companies_reference()
        }
        candidates = []
        for idx in range(
            max(block_start if block_start is not None else 0, min(date_idx, title_idx) - 2),
            min(next_boundary if next_boundary is not None else len(lines), max(date_idx, title_idx) + 3),
        ):
            if idx < 0 or idx >= len(lines):
                continue
            line = (lines[idx] or "").strip()
            if not line or re.match(r"^[\-\*\u2022]\s+", line):
                continue

            company = _extract_company(line, position)
            if not company or company == position:
                continue

            company_tokens = set(re.findall(r"[a-z0-9]+", company.lower()))
            if not company_tokens or company_tokens <= location_tokens:
                continue

            compact_company = re.sub(r"[^a-z0-9]+", " ", company.lower()).strip()
            has_marker = any(token in COMPANY_MARKERS for token in company_tokens)
            has_reference = any(ref and _has_boundary_phrase(compact_company, ref) for ref in company_refs)
            if idx == title_idx and not has_marker and not has_reference:
                continue

            score = 0.0
            if has_marker:
                score += 50.0
            if has_reference:
                score += 60.0
            if idx in (date_idx, title_idx):
                score += 25.0
            elif idx == title_idx - 1:
                score += 20.0
            elif idx == date_idx - 1:
                score += 10.0
            elif idx in (date_idx + 1, title_idx + 1):
                score += 15.0
            candidates.append((score, abs(idx - date_idx), idx, company))

        if not candidates:
            return None

        candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        _, _, idx, company = candidates[0]

        next_idx = idx + 1
        if (
            next_idx < len(lines)
            and company not in _get_companies_reference()
            and next_idx not in job_title_indexes
            and next_idx != title_idx
            and (next_boundary is None or next_idx < next_boundary)
        ):
            next_line = (lines[next_idx] or "").strip()
            if (
                next_line
                and not re.match(r"^[\-\*\u2022]\s+", next_line)
                and not detect_date_ranges(next_line)
                and "@" not in next_line
                and "http" not in next_line
                and len(next_line.split()) <= 4
            ):
                next_tokens = set(re.findall(r"[a-z0-9]+", next_line.lower()))
                if not (next_tokens and next_tokens <= location_only_tokens):
                    company = f"{company} {next_line}".strip(" ,-/")

        return company

    def _extract_location(lines, start_idx, end_idx):
        location_hint_tokens = _get_location_hint_tokens()
        location_records = _get_location_records()

        best_match = None
        best_score = float("-inf")

        for idx in range(max(0, start_idx - 2), min(len(lines), end_idx + 3)):
            line = (lines[idx] or "").strip()
            if not line:
                continue

            normalized_line = _strip_trailing_date_fragment(line)
            if not normalized_line:
                normalized_line = line

            line_lower = normalized_line.lower()

            for location in location_records:
                city = location["city"]
                province = location["province"]
                city_hit = _has_boundary_phrase(line_lower, city)
                if not city_hit:
                    continue

                province_hit = _has_boundary_phrase(line_lower, province)
                in_block_bonus = 8.0 if start_idx <= idx <= end_idx else 0.0
                province_bonus = 15.0 if province_hit else 0.0
                length_bonus = min(len(city.split()), 3) * 2.0
                score = in_block_bonus + province_bonus + length_bonus

                if score > best_score:
                    best_score = score
                    best_match = {
                        "city": city,
                        "province": province,
                    }

            tokens = [t[0] for t in _extract_word_tokens_with_positions(normalized_line)]
            token_set = set(tokens)

            if "," in normalized_line and (token_set & location_hint_tokens):
                continue

            if token_set & location_hint_tokens and len(tokens) <= 6:
                continue

        return best_match

    def _extract_role_descriptions(lines, date_idx, next_date_idx, job_title_indexes):
        roles = []
        location_hint_tokens = _get_location_hint_tokens() | {"indonesia"}
        start = date_idx + 1
        end = next_date_idx if next_date_idx is not None else len(lines)
        current = None
        section_markers = {
            "experience", "work experience", "professional experience",
            "education", "skills", "technical skills", "projects",
            "project experiences", "project/jobs record", "project jobs record",
            "certifications", "certification", "areas of expertise",
            "technical proficiencies", "publication", "summary", "profile",
        }

        for idx in range(start, end):
            line = (lines[idx] or "").strip()
            if not line:
                continue

            is_bullet = bool(re.match(r"^[\-\*\u2022]\s*", line))
            cleaned = re.sub(r"^(?:[\-\*\u2022]|cid:\d+)\s*", "", line, flags=re.IGNORECASE).strip()
            lowered = cleaned.lower()
            cleaned_tokens = [t[0] for t in _extract_word_tokens_with_positions(cleaned)]
            token_set = set(cleaned_tokens)

            if is_bullet:
                if current:
                    roles.append(current)
                current = cleaned
                continue

            if lowered.rstrip(":").strip() in section_markers:
                break
            if "@" in line or "http" in lowered:
                break
            if idx in job_title_indexes:
                break
            if cleaned_tokens and cleaned_tokens[0] in COMPANY_MARKERS:
                break
            if detect_date_ranges(line):
                if current is None:
                    continue
                break
            if "@" in line or "http" in lowered:
                break
            if sum(ch.isdigit() for ch in line) >= 8:
                if current is None:
                    continue
                break
            if "," in cleaned and token_set & location_hint_tokens:
                if current is None:
                    continue
                break
            if token_set and token_set <= location_hint_tokens:
                if current is None:
                    continue
                break

            if current is not None:
                current = f"{current} {cleaned}".strip()

        if current:
            roles.append(current)

        return roles or None

    results = []
    seen_pairs = set()

    date_ranges_by_line = _collect_date_ranges_by_line(lines)
    if not date_ranges_by_line:
        return []

    job_candidates = detect_job_titles_in_text(lines, threshold=76)
    date_line_indexes = [idx for idx, _ in date_ranges_by_line]

    allowed_experience_lines = None
    in_experience_section = False
    found_experience_section = False
    for idx, line in enumerate(lines):
        heading = (line or "").strip().lower().strip(" :|-")
        if heading in EXPERIENCE_SECTION_MARKERS:
            in_experience_section = True
            found_experience_section = True
            continue
        if heading in EXPERIENCE_SECTION_BREAK_MARKERS:
            in_experience_section = False
            continue
        if in_experience_section:
            if allowed_experience_lines is None:
                allowed_experience_lines = set()
            allowed_experience_lines.add(idx)
    if not found_experience_section:
        allowed_experience_lines = None

    date_line_index_set = set(date_line_indexes)
    existing_candidate_lines = {candidate["line_index"] for candidate in job_candidates}
    for date_idx in date_line_indexes:
        prev_idx = date_idx - 1
        if prev_idx < 0 or prev_idx in existing_candidate_lines:
            continue
        line = (lines[prev_idx] or "").strip()
        if not line or re.match(r"^[\-\*\u2022]\s+", line):
            continue
        if len(line.split()) > 7:
            continue
        if detect_date_ranges(line):
            leftover = re.sub(
                rf"\b(?:{MONTH_NAME_PATTERN})\b|\b(?:19|20)\d{{2}}\b|\b(?:to|until|sampai|present|now|current)\b|[|,\-–—]",
                " ",
                line,
                flags=re.IGNORECASE,
            )
            if len(leftover.split()) < 2:
                continue
        if _company_marker_score(line) > 0 or _is_noise_artifact_line(line):
            continue
        job_candidates.append({
            "title": line,
            "score": 80.0,
            "raw_score": 80.0,
            "match_type": "fallback_previous_line",
            "line_index": prev_idx,
            "char_start": 0,
            "char_end": len(line),
            "matched_text": line,
            "matched_word_count": len(line.split()),
        })
        existing_candidate_lines.add(prev_idx)

    for date_idx in date_line_indexes:
        if date_idx in existing_candidate_lines:
            continue
        line = (lines[date_idx] or "").strip()
        if not line or re.match(r"^[\-\*\u2022]\s+", line):
            continue
        leftover = re.sub(
            rf"\b(?:{MONTH_NAME_PATTERN})\b|\b(?:19|20)\d{{2}}\b|\b(?:to|until|sampai|present|now|current)\b|[|,\-–—]",
            " ",
            line,
            flags=re.IGNORECASE,
        )
        leftover = " ".join(leftover.split())
        if not (2 <= len(leftover.split()) <= 7):
            continue
        if _company_marker_score(line) > 0 or _is_noise_artifact_line(line):
            continue
        job_candidates.append({
            "title": line,
            "score": 40.0,
            "raw_score": 40.0,
            "match_type": "fallback_date_line",
            "line_index": date_idx,
            "char_start": 0,
            "char_end": len(line),
            "matched_text": line,
            "matched_word_count": len(line.split()),
        })
        existing_candidate_lines.add(date_idx)

    if not job_candidates:
        return []

    for i, (date_line_idx, ranges) in enumerate(date_ranges_by_line):
        if allowed_experience_lines is not None and date_line_idx not in allowed_experience_lines:
            continue

        prev_date_line_idx = None
        next_date_line_idx = None
        if i > 0:
            prev_date_line_idx = date_line_indexes[i - 1]
        if i + 1 < len(date_line_indexes):
            next_date_line_idx = date_line_indexes[i + 1]

        block_start_idx = max(0, date_line_idx - window_before)
        block_end_idx = min(len(lines) - 1, date_line_idx + window_after)

        if prev_date_line_idx is not None:
            block_start_idx = max(block_start_idx, prev_date_line_idx + 1)
        if next_date_line_idx is not None:
            block_end_idx = min(block_end_idx, next_date_line_idx - 1)

        date_line_text = lines[date_line_idx]
        date_line_education = is_education_line(date_line_text)
        date_line_job_context = JobContextLoader.is_relevant(date_line_text, threshold=0.45)
        date_line_company_score = _company_marker_score(date_line_text)
        date_line_employment_score = _employment_marker_score(date_line_text)
        date_line_education_marker_score = _education_marker_score(date_line_text)
        has_edu_synonym_keyword = _contains_edu_synonym_keyword(date_line_text)

        nearby_edu_synonym_keyword = any(
            _contains_edu_synonym_keyword(lines[idx])
            for idx in range(max(0, date_line_idx - 2), min(len(lines), date_line_idx + 3))
        )

        exp_section_score, edu_section_score = _section_bias(lines, date_line_idx, window=3)

        same_line_candidates = [
            c for c in job_candidates if c["line_index"] == date_line_idx
        ]

        same_line_best_raw_score = max(
            (c["raw_score"] for c in same_line_candidates),
            default=0.0
        )

        same_line_strong_job_title = same_line_best_raw_score >= strong_same_line_raw_score_threshold

        same_line_work_context_title = (
            len(same_line_candidates) > 0
            and same_line_best_raw_score >= 78.0
            and exp_section_score > edu_section_score
            and exp_section_score > 0
            and not has_edu_synonym_keyword
        )

        adjacent_line_indexes = [
            idx for idx in (date_line_idx - 1, date_line_idx, date_line_idx + 1)
            if 0 <= idx < len(lines)
        ]

        nearby_candidate_scores = [
            c["raw_score"] for c in job_candidates if c["line_index"] in adjacent_line_indexes
        ]
        nearby_best_raw_score = max(nearby_candidate_scores, default=0.0)

        nearby_company_signal = any(
            _company_marker_score(lines[idx]) > 0 for idx in adjacent_line_indexes
        )
        nearby_job_context_signal = any(
            JobContextLoader.is_relevant(lines[idx], threshold=0.45) for idx in adjacent_line_indexes
        )

        strong_nearby_work_signal = (
            nearby_best_raw_score >= 78.0
            and (nearby_company_signal or nearby_job_context_signal or exp_section_score > edu_section_score)
        )

        strong_same_line_work_signal = (
            (
                same_line_strong_job_title
                and (
                    date_line_company_score > 0
                    or date_line_employment_score > 0
                    or (exp_section_score > edu_section_score and exp_section_score > 0)
                )
            )
            or same_line_work_context_title
        )

        strong_education_signal = (
            has_edu_synonym_keyword
            or
            (
                nearby_edu_synonym_keyword
                and edu_section_score >= exp_section_score
                and date_line_company_score <= 0
                and date_line_employment_score <= 0
            )
            or
            date_line_education_marker_score >= 8
            or (
                date_line_education
                and edu_section_score > exp_section_score
            )
        )

        explicit_education_line = (
            has_edu_synonym_keyword
            or date_line_education_marker_score >= 8
        )

        in_explicit_experience_section = (
            allowed_experience_lines is not None and date_line_idx in allowed_experience_lines
        )
        if (
            not in_explicit_experience_section
            and (
                (date_line_education and not date_line_job_context)
                or strong_education_signal
            )
            and date_line_company_score <= 0
            and not strong_same_line_work_signal
            and (not strong_nearby_work_signal or explicit_education_line)
        ):
            continue

        candidate = _select_best_job_candidate_for_date_line(
            lines,
            job_candidates,
            date_line_idx,
            window_before=window_before,
            window_after=window_after,
            block_start_idx=block_start_idx,
            block_end_idx=block_end_idx
        )

        if not candidate:
            continue

        idx = candidate["line_index"]
        line = lines[idx]
        level_info = _extract_job_level(line)
        if not level_info:
            level_info = _extract_job_level(lines[date_line_idx])

        pair_key = (date_line_idx, candidate["title"]) 

        if pair_key in seen_pairs:
            continue

        seen_pairs.add(pair_key)

        for r in ranges:

            r["line_index"] = date_line_idx
            r["line_text"] = lines[date_line_idx]
            r["job_title"] = candidate["title"]
            r["job_title_score"] = candidate["raw_score"]
            r["job_title_match_type"] = candidate["match_type"]
            r["job_title_line_index"] = idx
            r["job_title_line_text"] = line
            r["job_title_level"] = level_info["level"] if level_info else None

            next_boundary = next_date_line_idx if next_date_line_idx is not None else None
            job_title_indexes = {item["line_index"] for item in job_candidates}
            r["position"] = candidate["title"]
            r["company"] = _find_company(
                lines,
                date_line_idx,
                idx,
                r["position"],
                block_start_idx,
                next_boundary,
                job_title_indexes,
            )
            r["employment_status"] = _extract_employment_status(r["line_text"])
            r["location"] = _extract_location(lines, date_line_idx, idx)
            r["role_descriptions"] = _extract_role_descriptions(
                lines,
                date_line_idx,
                next_boundary,
                job_title_indexes,
            )

            results.append(r)

    return _deduplicate_experience_results(results)