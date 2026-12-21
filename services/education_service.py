import re
import importlib
from functools import lru_cache

from rapidfuzz import fuzz

from services.reference_data_service import get_reference_values
from utils.edu_context_loader import EduContextLoader
from utils.fuzzy import fuzzy_contains
from utils.json_loader import load_json
from utils.month_loader import load_months


def _load_work_context_markers():
    module = importlib.import_module("utils.work_context_loader")
    return module.load_work_context_markers()


YEAR_PATTERN = re.compile(r"\b(19\d{2}|20\d{2})\b")
INSTITUTION_MARKERS = {
    "university", "universitas", "institute", "institut", "college",
    "school", "sekolah", "academy", "polytechnic", "politeknik", "faculty",
    "smk", "sma", "smp",
}
MONTH_VARIANTS = load_months()
MONTH_TOKENS = set(MONTH_VARIANTS.keys())
WORK_CONTEXT_MARKERS = _load_work_context_markers()
MAJOR_TOKEN_PHRASES = None
INSTITUTION_TOKEN_PHRASES = None
PRESENT_TOKENS = {"present", "current", "now", "saat ini"}
MONTH_NUMBER_TO_NAME = {
    1: "january",
    2: "february",
    3: "march",
    4: "april",
    5: "may",
    6: "june",
    7: "july",
    8: "august",
    9: "september",
    10: "october",
    11: "november",
    12: "december",
}

MONTH_REGEX = "|".join(sorted((re.escape(token) for token in MONTH_TOKENS), key=len, reverse=True))
DATE_TOKEN_PATTERN = rf"(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b"
DATE_RANGE_PATTERN = re.compile(
    rf"(?P<start>{DATE_TOKEN_PATTERN})\s*(?:-|to|until|till|s/d)\s*(?P<end>{DATE_TOKEN_PATTERN}|\bpresent\b|\bcurrent\b|\bnow\b|\bsaat ini\b)",
    re.IGNORECASE,
)
MONTH_WORD_PATTERN = re.compile(rf"\b(?:{MONTH_REGEX})\b", re.IGNORECASE)
DATE_SEPARATORS = ("-", "to", "until", "till", "s/d", "sd")
FULL_DATE_NUMERIC_PATTERN = re.compile(r"\b\d{1,2}[\/-]\d{1,2}[\/-]\d{2,4}\b")
MONTH_YEAR_NUMERIC_PATTERN = re.compile(r"\b\d{1,2}[\/-]\d{4}\b")
MONTH_YEAR_TEXT_PATTERN = re.compile(rf"\b(?:{MONTH_REGEX})\s+\d{{4}}\b", re.IGNORECASE)

def _normalize_text(text):
    text = (text or "").lower().strip()
    text = text.replace("–", "-")
    return re.sub(r"\s+", " ", text)


def _word_tokens(text):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _get_major_token_phrases():
    global MAJOR_TOKEN_PHRASES

    if MAJOR_TOKEN_PHRASES is not None:
        return MAJOR_TOKEN_PHRASES

    major_phrases = _get_reference_terms("majors")
    MAJOR_TOKEN_PHRASES = sorted(
        ((major, _word_tokens(major)) for major in major_phrases if major),
        key=lambda item: len(item[1]),
        reverse=True,
    )
    return MAJOR_TOKEN_PHRASES


def _get_institution_token_phrases():
    global INSTITUTION_TOKEN_PHRASES

    if INSTITUTION_TOKEN_PHRASES is not None:
        return INSTITUTION_TOKEN_PHRASES

    institution_phrases = _get_reference_terms("institutions")
    INSTITUTION_TOKEN_PHRASES = sorted(
        ((institution, _word_tokens(institution)) for institution in institution_phrases if institution),
        key=lambda item: len(item[1]),
        reverse=True,
    )
    return INSTITUTION_TOKEN_PHRASES


@lru_cache(maxsize=4)
def _get_reference_terms(reference_type):
    try:
        payload = get_reference_values(reference_type)
        return tuple(payload.get("values") or [])
    except Exception:
        return tuple()


def _contains_phrase_tokens(text_tokens, phrase_tokens):
    if not phrase_tokens or len(phrase_tokens) > len(text_tokens):
        return False

    max_start = len(text_tokens) - len(phrase_tokens) + 1
    for i in range(max_start):
        if text_tokens[i:i + len(phrase_tokens)] == phrase_tokens:
            return True

    return False


def _find_phrase_start(text_tokens, phrase_tokens):
    if not phrase_tokens or len(phrase_tokens) > len(text_tokens):
        return -1

    max_start = len(text_tokens) - len(phrase_tokens) + 1
    for i in range(max_start):
        if text_tokens[i:i + len(phrase_tokens)] == phrase_tokens:
            return i

    return -1


def _matches_edu_keyword(keyword, line_text, threshold):
    keyword_norm = _normalize_text(keyword)
    line_norm = _normalize_text(line_text)

    keyword_tokens = _word_tokens(keyword_norm)
    line_tokens = _word_tokens(line_norm)
    line_token_set = set(line_tokens)

    if not keyword_tokens or not line_tokens:
        return False

    # Single-token keywords (e.g. d3, s1, btech) must match exact token to avoid false positives.
    if len(keyword_tokens) == 1:
        return keyword_tokens[0] in line_token_set

    # Multi-token keywords must include their anchor token (first token) in the line.
    # This prevents mismatches like "master of ..." against "bachelor of ...".
    if keyword_tokens[0] not in line_token_set:
        return False

    if _contains_phrase_tokens(line_tokens, keyword_tokens):
        return True

    strict_threshold = max(threshold, 85)
    return fuzzy_contains(keyword_norm, line_norm, strict_threshold)


def _has_institution_and_year_signal(text):
    normalized = _normalize_text(text)
    if not normalized:
        return False

    years = YEAR_PATTERN.findall(normalized)
    if len(years) < 2:
        return False

    tokens = set(_word_tokens(normalized))

    has_institution = any(marker in tokens for marker in INSTITUTION_MARKERS)
    if not has_institution:
        return False

    # Guard: don't infer education from work-history lines that happen to mention university names.
    has_work_marker = any(marker in tokens for marker in WORK_CONTEXT_MARKERS)
    has_month_token = any(token in tokens for token in MONTH_TOKENS)
    if has_month_token:
        return False

    if has_work_marker:
        return False

    return True


def _clean_fragment(text):
    if not text:
        return None
    cleaned = re.sub(r"\s+", " ", text).strip(" ,;:-")
    return cleaned or None


def _extract_date_range(text):
    if not text:
        return None, None

    normalized_text = _normalize_text(text)

    match = DATE_RANGE_PATTERN.search(normalized_text)
    if match:
        start_raw = _normalize_text(match.group("start"))
        end_raw = _normalize_text(match.group("end"))
        end_raw = "present" if end_raw in PRESENT_TOKENS else end_raw
        return _clean_fragment(start_raw), _clean_fragment(end_raw)

    dates = _extract_date_tokens(normalized_text)

    has_separator = any(f" {sep} " in normalized_text for sep in DATE_SEPARATORS)
    if has_separator and len(dates) >= 2:
        return dates[0], dates[1]

    if len(dates) >= 2:
        return dates[0], dates[1]

    if len(dates) == 1:
        return None, dates[0]

    return None, None


def _extract_date_tokens(text):
    if not text:
        return []

    normalized_text = _normalize_text(text)
    matches = []
    occupied_ranges = []

    def is_overlapping(start, end):
        return any(start < taken_end and end > taken_start for taken_start, taken_end in occupied_ranges)

    def collect(pattern):
        for match in pattern.finditer(normalized_text):
            start, end = match.span()
            if is_overlapping(start, end):
                continue

            token = _clean_fragment(match.group(0))
            if not token:
                continue

            matches.append((start, token))
            occupied_ranges.append((start, end))

    collect(FULL_DATE_NUMERIC_PATTERN)
    collect(MONTH_YEAR_NUMERIC_PATTERN)
    collect(MONTH_YEAR_TEXT_PATTERN)
    collect(YEAR_PATTERN)

    matches.sort(key=lambda item: item[0])
    return [token for _, token in matches]


def _to_experience_date_object(raw_date):
    normalized = _normalize_text(raw_date)
    if not normalized:
        return None

    if normalized in PRESENT_TOKENS:
        return {
            "type": "current",
            "value": "now",
            "text": "now",
        }

    year_matches = YEAR_PATTERN.findall(normalized)
    year = int(year_matches[0]) if year_matches else None

    tokens = _word_tokens(normalized)
    month_name = None
    for token in tokens:
        if token in MONTH_VARIANTS:
            month_name = MONTH_VARIANTS[token]
            break

    if month_name and year is not None:
        return {
            "type": "month_year",
            "month": month_name,
            "year": year,
            "text": normalized,
        }

    if year is not None and ("/" in normalized or "-" in normalized):
        for sep in ("/", "-"):
            if sep not in normalized:
                continue

            parts = [part.strip() for part in normalized.split(sep) if part.strip()]
            if len(parts) != 2:
                continue

            left, right = parts
            month_number = None

            if len(left) == 4 and left.isdigit() and right.isdigit():
                year = int(left)
                month_number = int(right)
            elif len(right) == 4 and right.isdigit() and left.isdigit():
                year = int(right)
                month_number = int(left)

            if month_number is None:
                continue

            month_name = MONTH_NUMBER_TO_NAME.get(month_number)
            if month_name:
                return {
                    "type": "month_year",
                    "month": month_name,
                    "year": year,
                    "text": normalized,
                }

    if year is not None:
        return {
            "type": "year",
            "year": year,
            "text": normalized,
        }

    return None


def _extract_institution(text):
    if not text:
        return None

    text_norm = _normalize_text(text)
    sanitized = text_norm
    for sep in ["|", ";", ",", ":", "/", "\\", "(", ")", "[", "]", "{", "}", "-"]:
        sanitized = sanitized.replace(sep, " ")

    raw_tokens = _word_tokens(sanitized)
    if not raw_tokens:
        return None

    tokens = []
    for token in raw_tokens:
        if token in MONTH_TOKENS or token in PRESENT_TOKENS:
            continue

        if token.isdigit() and len(token) == 4:
            year_value = int(token)
            if 1900 <= year_value <= 2099:
                continue

        tokens.append(token)

    if not tokens:
        return None

    institution_token_phrases = _get_institution_token_phrases()

    for institution, institution_tokens in institution_token_phrases:
        if _contains_phrase_tokens(tokens, institution_tokens):
            return institution

    marker_indices = [idx for idx, token in enumerate(tokens) if token in INSTITUTION_MARKERS]
    if not marker_indices:
        return None

    stop_left_tokens = {
        "bachelor", "master", "magister", "sarjana", "diploma", "associate", "degree",
        "undergraduate", "postgraduate", "s1", "s2", "s3", "d1", "d2", "d3", "d4",
        "in", "of", "major", "majoring", "jurusan", "prodi", "program", "studi",
        "concentration", "specialization", "specialisation", "konsentrasi",
    }
    stop_right_tokens = {
        "gpa", "ipk", "thesis", "skripsi", "tesis", "project", "final", "cumlaude", "laude",
    }

    marker_idx = marker_indices[0]
    left = marker_idx
    right = marker_idx

    while left - 1 >= 0 and tokens[left - 1] not in stop_left_tokens:
        left -= 1

    max_right_window = 8
    while right + 1 < len(tokens) and (right - marker_idx) < max_right_window:
        if tokens[right + 1] in stop_right_tokens:
            break
        right += 1

    phrase_tokens = tokens[left:right + 1]
    phrase = " ".join(phrase_tokens).strip()
    return phrase or None


def _extract_major(text, raw_match=None):
    if not text:
        return None

    text_norm = _normalize_text(text)
    text_clean = DATE_RANGE_PATTERN.sub(" ", text_norm)
    text_clean = YEAR_PATTERN.sub(" ", text_clean)
    text_clean = MONTH_WORD_PATTERN.sub(" ", text_clean)
    text_tokens = _word_tokens(text_clean)
    if not text_tokens:
        return None

    candidate_token_spans = []

    if raw_match:
        raw_tokens = _word_tokens(raw_match)
        raw_pos = _find_phrase_start(text_tokens, raw_tokens)
        if raw_pos >= 0:
            tail_tokens = text_tokens[raw_pos + len(raw_tokens):]

            connector_tokens = {
                "in", "of", "major", "majoring", "jurusan", "prodi", "program",
                "studi", "concentration", "specialization", "specialisation", "konsentrasi",
            }
            while tail_tokens and tail_tokens[0] in connector_tokens:
                tail_tokens = tail_tokens[1:]

            if tail_tokens:
                candidate_token_spans.append(tail_tokens)

    candidate_token_spans.append(text_tokens)

    major_token_phrases = _get_major_token_phrases()

    for candidate_tokens in candidate_token_spans:
        for major_phrase, major_tokens in major_token_phrases:
            if not major_tokens:
                continue

            if _contains_phrase_tokens(candidate_tokens, major_tokens):
                return major_phrase

    return None


def _extract_descriptions(lines, anchor_idx, stop_indices, max_scan=4):
    descriptions = []
    for i in range(anchor_idx + 1, min(len(lines), anchor_idx + 1 + max_scan)):
        if i in stop_indices:
            break

        line = (lines[i] or "").strip()
        if not line:
            break

        if line.lower().strip(" :").rstrip(":") in {
            "education", "skills", "areas of expertise", "area of expertise",
            "certifications", "certification", "technical proficiencies",
            "technical proficiency", "experience", "work experience",
            "professional experience", "projects", "project experiences",
            "summary", "professional summary",
        }:
            break

        if not re.match(r"^[\-\*\u2022]\s+", line):
            continue

        bullet_text = re.sub(r"^[\-\*\u2022]\s+", "", line).strip()
        if bullet_text:
            descriptions.append(bullet_text)

    return descriptions or None


def _extract_education_details(level, lines, stop_indices):
    line_idx = level.get("line_index", -1)
    line_text = level.get("line_text", "")

    current_line = line_text
    prev_line_2 = lines[line_idx - 2] if 0 <= line_idx - 2 < len(lines) else ""
    next_line = lines[line_idx + 1] if 0 <= line_idx + 1 < len(lines) else ""
    next_line_2 = lines[line_idx + 2] if 0 <= line_idx + 2 < len(lines) else ""
    next_line_3 = lines[line_idx + 3] if 0 <= line_idx + 3 < len(lines) else ""
    prev_line = lines[line_idx - 1] if 0 <= line_idx - 1 < len(lines) else ""

    primary_context = " | ".join(part for part in [current_line, next_line, next_line_2] if part)
    fallback_context = " | ".join(part for part in [prev_line_2, prev_line, current_line] if part)
    extended_context = " | ".join(
        part for part in [prev_line_2, prev_line, current_line, next_line, next_line_2, next_line_3] if part
    )

    line_candidates = [
        (-2, prev_line_2),
        (-1, prev_line),
        (0, current_line),
        (1, next_line),
        (2, next_line_2),
        (3, next_line_3),
    ]

    institution_candidates = [
        prev_line_2,
        prev_line,
        current_line,
        next_line,
        next_line_2,
        primary_context,
        fallback_context,
    ]
    institution = None
    for candidate in institution_candidates:
        institution = _extract_institution(candidate)
        if institution:
            break

    date_candidates = []
    for distance, candidate_line in line_candidates:
        if not candidate_line:
            continue

        start_candidate, end_candidate = _extract_date_range(candidate_line)
        if not start_candidate and not end_candidate:
            continue

        same_institution_line = False
        if institution:
            same_institution_line = _extract_institution(candidate_line) == institution

        date_candidates.append({
            "distance": distance,
            "start": start_candidate,
            "end": end_candidate,
            "same_institution_line": same_institution_line,
        })

    start_date = None
    end_date = None

    if date_candidates:
        best_candidate = sorted(
            date_candidates,
            key=lambda item: (
                0 if item["same_institution_line"] else 1,
                abs(item["distance"]),
                0 if item["distance"] <= 0 else 1,
            ),
        )[0]

        start_date = best_candidate["start"]
        end_date = best_candidate["end"]

    if not start_date and not end_date:
        start_date, end_date = _extract_date_range(primary_context)
    if not start_date and not end_date:
        start_date, end_date = _extract_date_range(fallback_context)
    if not start_date and not end_date:
        start_date, end_date = _extract_date_range(extended_context)

    major = (
        _extract_major(current_line, raw_match=level.get("raw_match"))
        or _extract_major(primary_context)
        or _extract_major(fallback_context)
    )
    descriptions = _extract_descriptions(lines, line_idx, stop_indices)

    return {
        "degree": level.get("degree_display") or level["normalized_label"],
        "major": major,
        "institution": institution,
        "start_date": _to_experience_date_object(start_date),
        "end_date": _to_experience_date_object(end_date),
        "descriptions": descriptions,
    }


def _build_degree_display_map(edu_synonyms):
    def _alnum(text):
        return re.sub(r"[^a-z0-9]", "", text or "")

    grouped = {}
    for keyword, label in edu_synonyms.items():
        grouped.setdefault(label, []).append(_normalize_text(keyword))

    degree_display_map = {}

    for label, keywords in grouped.items():
        candidates = [kw for kw in keywords if kw]
        if not candidates:
            degree_display_map[label] = label
            continue

        label_alnum = _alnum(label)

        exact_match = next((kw for kw in candidates if kw == label), None)
        if exact_match:
            degree_display_map[label] = exact_match
            continue

        normalized_match = next((kw for kw in candidates if _alnum(kw) == label_alnum), None)
        if normalized_match:
            degree_display_map[label] = normalized_match
            continue

        word_like = [kw for kw in candidates if re.fullmatch(r"[a-z ]+", kw)]
        if word_like:
            degree_display_map[label] = min(word_like, key=len)
            continue

        degree_display_map[label] = candidates[0]

    return degree_display_map


def extract_education_level(
    lines,
    synonym_path="data/edu_synonyms.json",
    level_path="data/edu_levels.json",
    threshold=70
):

    edu_synonyms = load_json(synonym_path)
    edu_levels = load_json(level_path)
    degree_display_map = _build_degree_display_map(edu_synonyms)

    if isinstance(lines, str):
        lines = [part for part in lines.splitlines() if part.strip()]

    grouped_levels = []
    inferred_levels = []
    has_synonym_match = False

    for idx, line in enumerate(lines):
        line_text = (line or "").strip()
        if not line_text:
            continue

        normalized_line = _normalize_text(line_text)
        line_matches = []

        for keyword, normalized_label in edu_synonyms.items():
            if not _matches_edu_keyword(keyword, normalized_line, threshold):
                continue

            level_value = edu_levels.get(normalized_label)
            if level_value is None:
                continue

            line_matches.append({
                "raw_match": keyword,
                "normalized_label": normalized_label,
                "normalized_level": level_value,
            })

        if line_matches:
            has_synonym_match = True
            best_match = max(
                line_matches,
                key=lambda item: (
                    len(_word_tokens(item["raw_match"])),
                    len(item["raw_match"]),
                    item["normalized_level"],
                ),
            )
            grouped_levels.append({
                **best_match,
                "line_index": idx,
                "line_text": line_text,
                "source": "synonym",
            })
            continue

        if _has_institution_and_year_signal(normalized_line):
            inferred_label = "bachelor"
            inferred_levels.append({
                "raw_match": "institution_year_pattern",
                "normalized_label": inferred_label,
                "normalized_level": edu_levels.get(inferred_label, 6),
                "line_index": idx,
                "line_text": line_text,
                "source": "institution_year_inference",
            })

    # Keep institution-year as a true fallback: only use it when no explicit education synonym matched.
    if not has_synonym_match and inferred_levels:
        grouped_levels.extend(inferred_levels)

    filtered_levels = [
        level
        for level in grouped_levels
        if level.get("source") == "institution_year_inference"
        or EduContextLoader.is_relevant(level["line_text"], threshold=0.45)
    ]

    if not filtered_levels:
        return None

    unique_levels = []
    similarity_threshold = 85

    for level in filtered_levels:
        if any(
            fuzz.ratio(level["line_text"].lower(), existing["line_text"].lower()) > similarity_threshold
            and level["normalized_label"] == existing["normalized_label"]
            for existing in unique_levels
        ):
            continue

        unique_levels.append({
            "raw_match": level["raw_match"],
            "normalized_label": level["normalized_label"],
            "normalized_level": level["normalized_level"],
            "line_text": level["line_text"],
            "line_index": level.get("line_index"),
            "degree_display": degree_display_map.get(level["normalized_label"], level["normalized_label"]),
        })

    stop_indices = {item["line_index"] for item in unique_levels if isinstance(item.get("line_index"), int)}

    enriched_levels = []
    last_institution = None
    last_institution_line = None
    for level in unique_levels:
        detail = _extract_education_details(level, lines, stop_indices)
        if detail["institution"]:
            last_institution = detail["institution"]
            last_institution_line = level.get("line_index")
        elif (
            last_institution
            and isinstance(level.get("line_index"), int)
            and isinstance(last_institution_line, int)
            and level["line_index"] - last_institution_line <= 12
        ):
            detail["institution"] = last_institution
        enriched_levels.append({
            # "raw_match": level["raw_match"],
            # "normalized_label": level["normalized_label"],
            # "normalized_level": level["normalized_level"],
            # "line_text": level["line_text"],
            "degree": detail["degree"],
            "major": detail["major"],
            "institution": detail["institution"],
            "start_date": detail["start_date"],
            "end_date": detail["end_date"],
            "descriptions": detail["descriptions"],
        })

    return enriched_levels if enriched_levels else None

    # if edu_from == "cv":
    #     highest = max(found_levels, key=lambda x: x["normalized_level"])
    # else:
    #     highest = min(found_levels, key=lambda x: x["normalized_level"])

    # return highest