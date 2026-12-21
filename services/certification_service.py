import csv
import re
from functools import lru_cache
from typing import Any

from rapidfuzz import fuzz, process

from services.reference_data_service import get_reference_values
from utils.json_loader import load_json
from utils.month_loader import load_months


CERT_KEYWORDS = {
    "certified",
    "certification",
    "certificate",
    "licensed",
    "license",
    "credential",
    "badge",
}

MONTH_TOKENS = set(load_months().keys())
MONTH_REGEX = "|".join(sorted((re.escape(token) for token in MONTH_TOKENS), key=len, reverse=True))
DATE_TOKEN_PATTERN = re.compile(
    rf"(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b",
    re.IGNORECASE,
)
DATE_RANGE_PATTERN = re.compile(
    rf"(?P<start>(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b)\s*(?:-|to|until|till|s/d|sd)\s*(?P<end>(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b|\bpresent\b|\bcurrent\b|\bnow\b)",
    re.IGNORECASE,
)
ISSUE_PATTERN = re.compile(
    rf"\b(?:issued|issue\s+date|obtained|earned)\b\s*[:\-]?\s*(?P<date>(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b)",
    re.IGNORECASE,
)
EXPIRY_PATTERN = re.compile(
    rf"\b(?:expires?|expired|valid\s+until|valid\s+through)\b\s*[:\-]?\s*(?P<date>(?:\b(?:{MONTH_REGEX})\b\s+)?\b(?:19\d{{2}}|20\d{{2}})\b|\bpresent\b|\bcurrent\b|\bnow\b)",
    re.IGNORECASE,
)
CREDENTIAL_ID_PATTERN = re.compile(
    r"\b(?:credential\s*id|certificate\s*id|cert\s*id|license\s*no|license\s*number|id)\b\s*[:#\-]?\s*(?P<id>[a-z0-9\-_/]{4,})",
    re.IGNORECASE,
)
ISSUER_CUE_PATTERN = re.compile(
    r"\b(?:issued\s+by|by|from)\b\s*[:\-]?\s*(?P<issuer>[a-z0-9&.,\- ]{2,80})",
    re.IGNORECASE,
)
SEPARATOR_PATTERN = re.compile(r"[,;|]+|[\u2022\u2023\u25E6\u2043\u2219\u25CF\u25AA\u25AB\u00B7]+")


def _normalize_text(text: str) -> str:
    out = (text or "").lower().strip()
    out = out.replace("\u2013", "-").replace("\u2014", "-")
    out = re.sub(r"\s+", " ", out)
    return out


def _word_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#.]+", (text or "").lower())


def _load_certification_terms() -> list[str]:
    try:
        payload = get_reference_values("certifications")
        values = payload.get("values") or []
        cleaned = [str(item).strip() for item in values if isinstance(item, str) and str(item).strip()]
        if cleaned:
            return cleaned
    except Exception:
        pass

    terms = []
    seen = set()

    with open("data/certifications_list.csv", "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw = (row.get("certification") or "").strip()
            if not raw:
                continue
            key = raw.lower()
            if key in seen:
                continue
            seen.add(key)
            terms.append(raw)

    return terms


@lru_cache(maxsize=1)
def _load_issuers() -> list[str]:
    issuers = []
    seen = set()

    with open("data/certification_issuers.csv", "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            raw = (row.get("issuer") or "").strip()
            if not raw:
                continue
            key = raw.lower()
            if key in seen:
                continue
            seen.add(key)
            issuers.append(raw)

    return issuers


@lru_cache(maxsize=1)
def _load_synonyms() -> dict[str, str]:
    raw = load_json("data/certification_synonyms.json")
    return {_normalize_text(k): v for k, v in raw.items()}


@lru_cache(maxsize=1)
def _load_section_markers() -> set[str]:
    return {_normalize_text(item) for item in load_json("data/certification_section_markers.json")}


@lru_cache(maxsize=1)
def _load_section_break_markers() -> set[str]:
    return {_normalize_text(item) for item in load_json("data/certification_section_break_markers.json")}


@lru_cache(maxsize=1)
def _load_non_concepts() -> set[str]:
    return {_normalize_text(item) for item in load_json("data/certification_non_concepts.json")}


def _looks_like_section_marker(text: str) -> bool:
    return _normalize_text(text).rstrip(":") in _load_section_markers()


def _looks_like_section_break(text: str) -> bool:
    return _normalize_text(text).rstrip(":") in _load_section_break_markers()


def _contains_phrase_tokens(text_tokens: list[str], phrase_tokens: list[str]) -> bool:
    if not phrase_tokens or len(phrase_tokens) > len(text_tokens):
        return False

    max_start = len(text_tokens) - len(phrase_tokens) + 1
    for i in range(max_start):
        if text_tokens[i:i + len(phrase_tokens)] == phrase_tokens:
            return True

    return False


def _split_segments(line: str) -> list[str]:
    normalized = (line or "").strip()
    if not normalized:
        return []

    protected = SEPARATOR_PATTERN.sub(" , ", normalized)
    protected = re.sub(r"\s+-\s+", " , ", protected)
    parts = [p.strip(" .:-") for p in protected.split(",") if p and p.strip(" .:-")]
    return parts


def _clean_segment_for_name(text: str) -> str:
    working = (text or "").strip()
    working = re.sub(r"^(?:[-*\u2022]\s*)+", "", working)
    working = CREDENTIAL_ID_PATTERN.sub("", working)
    working = ISSUE_PATTERN.sub("", working)
    working = EXPIRY_PATTERN.sub("", working)
    working = DATE_RANGE_PATTERN.sub("", working)
    working = DATE_TOKEN_PATTERN.sub("", working)
    working = ISSUER_CUE_PATTERN.sub("", working)
    working = re.sub(r"\s+", " ", working)
    return working.strip(" ,:;-/")


def _is_non_concept(text: str) -> bool:
    normalized = _normalize_text(text)
    if not normalized:
        return True

    if normalized in _load_non_concepts():
        return True

    tokens = _word_tokens(normalized)
    if not tokens:
        return True

    non_concepts = _load_non_concepts()
    for phrase in non_concepts:
        phrase_tokens = _word_tokens(phrase)
        if _contains_phrase_tokens(tokens, phrase_tokens):
            return True

    return False


def _expand_ngram_candidates(segment: str, max_n: int = 7) -> list[str]:
    tokens = _word_tokens(segment)
    if not tokens:
        return []

    candidates = {" ".join(tokens)}
    limit = min(max_n, len(tokens))
    for n in range(2, limit + 1):
        for i in range(len(tokens) - n + 1):
            phrase = " ".join(tokens[i:i + n]).strip()
            if phrase:
                candidates.add(phrase)

    return list(candidates)


def _has_cert_keyword(text: str) -> bool:
    token_set = set(_word_tokens(text))
    if token_set & CERT_KEYWORDS:
        return True

    for issuer in _load_issuers():
        issuer_tokens = _word_tokens(issuer)
        if issuer_tokens and _contains_phrase_tokens(_word_tokens(text), issuer_tokens):
            return True

    return False


def _match_from_synonyms(phrase: str) -> dict[str, Any] | None:
    synonyms = _load_synonyms()
    normalized_phrase = _normalize_text(phrase)
    if not normalized_phrase:
        return None

    if normalized_phrase in synonyms:
        canonical = synonyms[normalized_phrase]
        return {
            "certification": canonical,
            "lexical_score": 100.0,
            "source": "synonym_exact",
        }

    best = process.extractOne(
        normalized_phrase,
        list(synonyms.keys()),
        scorer=fuzz.ratio,
        score_cutoff=92,
    )
    if not best:
        return None

    key, score, _ = best
    return {
        "certification": synonyms[key],
        "lexical_score": float(score),
        "source": "synonym_fuzzy",
    }


def _match_from_reference(phrase: str) -> dict[str, Any] | None:
    cert_terms = _load_certification_terms()
    if not cert_terms:
        return None

    phrase_norm = _normalize_text(phrase)
    if not phrase_norm:
        return None

    exact = next((term for term in cert_terms if _normalize_text(term) == phrase_norm), None)
    if exact:
        return {
            "certification": exact,
            "lexical_score": 100.0,
            "source": "reference_exact",
        }

    best = process.extractOne(
        phrase_norm,
        cert_terms,
        processor=lambda x: _normalize_text(x),
        scorer=fuzz.token_sort_ratio,
        score_cutoff=82,
    )
    if not best:
        return None

    matched_term, score, _ = best
    return {
        "certification": matched_term,
        "lexical_score": float(score),
        "source": "reference_fuzzy",
    }


def _best_cert_match(segment: str) -> dict[str, Any] | None:
    best_match = None

    for phrase in _expand_ngram_candidates(segment):
        syn = _match_from_synonyms(phrase)
        if syn and (not best_match or syn["lexical_score"] > best_match["lexical_score"]):
            best_match = syn

        ref = _match_from_reference(phrase)
        if ref and (not best_match or ref["lexical_score"] > best_match["lexical_score"]):
            best_match = ref

    return best_match


def _extract_date_fields(text: str) -> tuple[str | None, str | None]:
    normalized = _normalize_text(text)
    if not normalized:
        return None, None

    issue_date = None
    expiry_date = None

    issue_match = ISSUE_PATTERN.search(normalized)
    if issue_match:
        issue_date = issue_match.group("date")

    expiry_match = EXPIRY_PATTERN.search(normalized)
    if expiry_match:
        expiry_date = expiry_match.group("date")

    if issue_date and expiry_date:
        return issue_date, expiry_date

    range_match = DATE_RANGE_PATTERN.search(normalized)
    if range_match:
        return issue_date or range_match.group("start"), expiry_date or range_match.group("end")

    date_tokens = [m.group(0).strip() for m in DATE_TOKEN_PATTERN.finditer(normalized)]
    if len(date_tokens) >= 2:
        return issue_date or date_tokens[0], expiry_date or date_tokens[1]

    if len(date_tokens) == 1 and not issue_date and not expiry_date:
        return date_tokens[0], None

    return issue_date, expiry_date


def _extract_issuer(text: str) -> str | None:
    normalized = _normalize_text(text)
    if not normalized:
        return None

    for issuer in _load_issuers():
        issuer_norm = _normalize_text(issuer)
        if not issuer_norm:
            continue
        pattern = rf"(?<![a-z0-9]){re.escape(issuer_norm)}(?![a-z0-9])"
        if re.search(pattern, normalized):
            return issuer

    cue = ISSUER_CUE_PATTERN.search(normalized)
    if cue:
        issuer = cue.group("issuer").strip(" .,:;-")
        return issuer or None

    return None


def _extract_credential_id(text: str) -> str | None:
    normalized = _normalize_text(text)
    if not normalized:
        return None

    match = CREDENTIAL_ID_PATTERN.search(normalized)
    if not match:
        return None

    return match.group("id").strip()


def _score_candidate(segment: str, in_section: bool, match: dict[str, Any] | None) -> float:
    lexical = match["lexical_score"] if match else 0.0
    has_keyword = _has_cert_keyword(segment)
    has_date = bool(_extract_date_fields(segment)[0] or _extract_date_fields(segment)[1])
    has_issuer = _extract_issuer(segment) is not None

    score = 0.60 * lexical
    score += 20.0 if in_section else 0.0
    score += 12.0 if has_keyword else 0.0
    score += 6.0 if has_date else 0.0
    score += 6.0 if has_issuer else 0.0

    if not match and not in_section:
        score -= 20.0

    # In a dedicated certification section, allow weaker lexical signal.
    if in_section and not match:
        score += 16.0

    return float(score)


def _collect_candidates(lines: list[str]) -> list[dict[str, Any]]:
    results = []
    in_cert_section = False

    for idx, raw_line in enumerate(lines):
        line = (raw_line or "").strip()
        if not line:
            continue

        if _looks_like_section_marker(line):
            in_cert_section = True
            continue

        if _looks_like_section_break(line):
            in_cert_section = False

        segments = _split_segments(line)
        if not segments:
            continue

        for segment in segments:
            if _is_non_concept(segment):
                continue

            cleaned = _clean_segment_for_name(segment)
            if not cleaned or _is_non_concept(cleaned):
                continue

            if in_cert_section and cleaned in {issuer.lower() for issuer in _load_issuers()}:
                continue

            match = _best_cert_match(cleaned)
            score = _score_candidate(cleaned, in_cert_section, match)

            min_score = 30.0 if in_cert_section else 55.0
            if score < min_score:
                continue

            if match:
                cert_name = match["certification"]
                source = match["source"]
            elif in_cert_section and (len(_word_tokens(cleaned)) >= 2 or _has_cert_keyword(cleaned)):
                cert_name = cleaned
                source = "section_fallback"
            else:
                continue

            results.append(
                {
                    "line_index": idx,
                    "line_text": line,
                    "segment": cleaned,
                    "certification": cert_name,
                    "score": round(score, 3),
                    "source": source,
                }
            )

    return results


def _collect_date_lines(lines: list[str]) -> list[dict[str, Any]]:
    date_lines = []

    for idx, line in enumerate(lines):
        issue_date, expiry_date = _extract_date_fields(line)
        if not issue_date and not expiry_date:
            continue

        date_lines.append(
            {
                "line_index": idx,
                "line_text": line,
                "issue_date": issue_date,
                "expiry_date": expiry_date,
            }
        )

    return date_lines


def _pair_dates_to_candidates(
    candidates: list[dict[str, Any]],
    date_lines: list[dict[str, Any]],
    window_before: int = 2,
    window_after: int = 2,
) -> None:
    if not candidates or not date_lines:
        return

    assigned = set()

    for date_line in date_lines:
        d_idx = date_line["line_index"]
        best_idx = None
        best_rank = float("-inf")

        for cand_idx, candidate in enumerate(candidates):
            if cand_idx in assigned:
                continue

            c_idx = candidate["line_index"]
            if c_idx < d_idx - window_before or c_idx > d_idx + window_after:
                continue

            distance = abs(c_idx - d_idx)
            rank = candidate["score"] - (distance * 7.0)
            if distance == 0:
                rank += 10.0
            if rank > best_rank:
                best_rank = rank
                best_idx = cand_idx

        if best_idx is None:
            continue

        target = candidates[best_idx]
        if not target.get("issue_date"):
            target["issue_date"] = date_line.get("issue_date")
        if not target.get("expiry_date"):
            target["expiry_date"] = date_line.get("expiry_date")
        assigned.add(best_idx)


def _enrich_candidate(candidate: dict[str, Any], lines: list[str]) -> dict[str, Any]:
    idx = candidate["line_index"]
    segment = candidate["segment"]

    issue_date, expiry_date = _extract_date_fields(segment)
    issuer = _extract_issuer(segment)
    credential_id = _extract_credential_id(segment)

    if not issuer:
        for probe_idx in range(max(0, idx - 1), min(len(lines), idx + 2)):
            issuer = _extract_issuer(lines[probe_idx])
            if issuer:
                break

    if not issue_date and not expiry_date:
        for probe_idx in range(max(0, idx - 1), min(len(lines), idx + 2)):
            issue_date, expiry_date = _extract_date_fields(lines[probe_idx])
            if issue_date or expiry_date:
                break

    return {
        "certification": candidate["certification"],
        "issuer": issuer,
        "issue_date": candidate.get("issue_date") or issue_date,
        "expiry_date": candidate.get("expiry_date") or expiry_date,
        "credential_id": credential_id,
        "line_index": idx,
        "line_text": candidate["line_text"],
        "score": candidate["score"],
        "source": candidate["source"],
    }


def _deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    best_by_key: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    for item in items:
        key = (
            _normalize_text(item.get("certification") or ""),
            _normalize_text(item.get("issuer") or ""),
            _normalize_text(item.get("issue_date") or ""),
            _normalize_text(item.get("expiry_date") or ""),
        )
        existing = best_by_key.get(key)
        if not existing or item["score"] > existing["score"]:
            best_by_key[key] = item

    return sorted(best_by_key.values(), key=lambda x: (-x["score"], x["line_index"]))


def _to_lines(lines: list[str] | str | None) -> list[str]:
    if lines is None:
        return []
    if isinstance(lines, str):
        return [part.strip() for part in lines.splitlines() if part and part.strip()]
    return [str(part).strip() for part in lines if str(part).strip()]


def _to_public_item(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "nama_sertifikasi": item.get("certification"),
        "penerbit": item.get("issuer"),
        "nomor_sertifikasi": item.get("credential_id"),
        "tanggal_terbit": item.get("issue_date"),
        "tanggal_berlaku_kadaluarsa": item.get("expiry_date"),
    }


def extract_certifications(lines: list[str] | str) -> list[dict[str, Any]]:
    normalized_lines = _to_lines(lines)
    if not normalized_lines:
        return []

    candidates = _collect_candidates(normalized_lines)
    if not candidates:
        return []

    date_lines = _collect_date_lines(normalized_lines)
    _pair_dates_to_candidates(candidates, date_lines)

    enriched = [_enrich_candidate(candidate, normalized_lines) for candidate in candidates]
    deduped = _deduplicate(enriched)
    return [_to_public_item(item) for item in deduped]
