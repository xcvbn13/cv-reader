import re
import unicodedata
from functools import lru_cache

from utils.json_loader import load_json


@lru_cache(maxsize=1)
def _load_section_markers() -> set[str]:
    return {
        (item or "").strip().lower()
        for item in load_json("data/summary_section_markers.json")
        if isinstance(item, str) and item.strip()
    }


@lru_cache(maxsize=1)
def _load_section_break_markers() -> set[str]:
    return {
        (item or "").strip().lower()
        for item in load_json("data/summary_section_break_markers.json")
        if isinstance(item, str) and item.strip()
    }


def _normalize_text(text: str) -> str:
    out = unicodedata.normalize("NFKC", text or "")
    out = out.replace("\u2013", "-").replace("\u2014", "-")
    return " ".join(out.split())


def _normalize_section_label(text: str) -> str:
    # Normalize decorated headings like "skills ______" into "skills".
    candidate = _normalize_text(text).lower()
    for symbol in ("_", "=", "-"):
        while symbol * 2 in candidate:
            candidate = candidate.replace(symbol * 2, " ")

    candidate = " ".join(candidate.split()).strip(" :|-")
    return candidate


def _looks_like_section_marker(text: str) -> bool:
    candidate = _normalize_section_label(text)
    return candidate in _load_section_markers()


def _looks_like_section_break(text: str) -> bool:
    candidate = _normalize_section_label(text)
    return candidate in _load_section_break_markers()


def _to_lines(lines: list[str] | str | None) -> list[str]:
    if lines is None:
        return []

    if isinstance(lines, str):
        return [part.strip() for part in lines.splitlines() if part and part.strip()]

    return [str(part).strip() for part in lines if str(part).strip()]


def _is_contact_or_header_line(text: str) -> bool:
    line = (text or "").strip()
    if not line:
        return True

    lowered = line.lower()

    if "@" in lowered:
        return True

    if "http://" in lowered or "https://" in lowered or "www." in lowered:
        return True

    digit_count = sum(ch.isdigit() for ch in line)
    if digit_count >= 8:
        return True

    contact_tokens = {
        "linkedin", "github", "portfolio", "address", "phone", "mobile", "email",
    }
    if any(token in lowered for token in contact_tokens):
        return True

    if len(line.split()) <= 2 and line.replace(" ", "").isalpha():
        return True

    return False


def _is_summary_candidate(text: str) -> bool:
    line = _normalize_text(text)
    if not line:
        return False

    if _is_contact_or_header_line(line):
        return False

    words = line.split()
    if len(words) < 6:
        return False

    # Likely a skills list row (e.g. "- golang | php | ..."), not a profile summary sentence.
    if line.count("|") >= 2:
        return False

    lowered = line.lower().strip()
    if lowered.startswith("-") and "|" in lowered:
        return False

    if ":" in line or lowered.startswith(("-", "*", "\u2022")):
        return False

    if re.search(r"\b(?:19|20)\d{2}\b", line):
        return False

    if _looks_like_section_marker(line) or _looks_like_section_break(line):
        return False

    return True


def _extract_from_summary_section(lines: list[str]) -> list[str]:
    collected = []
    in_summary = False

    for line in lines:
        normalized_line = _normalize_text(line)
        if not normalized_line:
            continue

        lowered = normalized_line.lower()

        if _looks_like_section_marker(lowered):
            in_summary = True
            continue

        marker, sep, payload = lowered.partition(":")
        marker = marker.strip()
        if sep and 3 <= len(marker) <= 40 and marker.replace(" ", "").isalpha() and _looks_like_section_marker(marker):
            in_summary = True
            normalized_payload = normalized_line.split(":", 1)[1].strip()
            if _is_summary_candidate(normalized_payload):
                collected.append(normalized_payload)
            continue

        if in_summary and _looks_like_section_break(lowered):
            break

        if in_summary and _is_summary_candidate(normalized_line):
            collected.append(normalized_line)

    return collected


def _extract_from_top_lines(lines: list[str], max_scan_lines: int = 18) -> list[str]:
    collected = []

    for line in lines[:max_scan_lines]:
        normalized_line = _normalize_text(line)
        if not normalized_line:
            continue

        if _looks_like_section_marker(normalized_line.lower()) or _looks_like_section_break(normalized_line.lower()):
            if collected:
                break
            # Stop fallback scan once first structured section starts.
            break

        if _is_summary_candidate(normalized_line):
            collected.append(normalized_line)

        if len(collected) >= 15:
            break

    return collected


def _merge_lines(lines: list[str], max_chars: int) -> str | None:
    if not lines:
        return None

    merged = " ".join(lines)
    merged = " ".join(merged.split()).strip()

    if not merged:
        return None

    if len(merged) > max_chars:
        merged = merged[:max_chars].rstrip(" ,;:") + "..."

    return merged


def extract_summary_profile(lines: list[str] | str | None, max_chars: int = 1500) -> str | None:
    normalized_lines = _to_lines(lines)
    if not normalized_lines:
        return None

    from_summary_section = _extract_from_summary_section(normalized_lines)
    if from_summary_section:
        return _merge_lines(from_summary_section, max_chars=max_chars)

    from_top_lines = _extract_from_top_lines(normalized_lines)
    return _merge_lines(from_top_lines, max_chars=max_chars)


def prewarm_summary_profile_resources() -> None:
    _load_section_markers()
    _load_section_break_markers()
