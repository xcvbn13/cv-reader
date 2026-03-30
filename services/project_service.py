from functools import lru_cache

from services.skills_service import extract_skills
from utils.json_loader import load_json


def _normalize_text(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _normalize_heading(text: str) -> str:
    candidate = _normalize_text(text)
    for symbol in ("_", "=", "-"):
        while symbol * 2 in candidate:
            candidate = candidate.replace(symbol * 2, " ")
    return " ".join(candidate.split()).strip(" :|-")


def _strip_bullet(text: str) -> str:
    candidate = (text or "").strip()
    while candidate.startswith(("-", "*", "•")):
        candidate = candidate[1:].strip()
    return candidate


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = f" {_normalize_text(text)} "
    normalized_phrase = f" {_normalize_text(phrase)} "
    return normalized_phrase in normalized_text


@lru_cache(maxsize=1)
def _load_section_markers() -> set[str]:
    return {
        _normalize_heading(item)
        for item in load_json("data/project_section_markers.json")
        if isinstance(item, str) and item.strip()
    }


@lru_cache(maxsize=1)
def _load_section_break_markers() -> set[str]:
    return {
        _normalize_heading(item)
        for item in load_json("data/project_section_break_markers.json")
        if isinstance(item, str) and item.strip()
    }


@lru_cache(maxsize=1)
def _load_role_keywords() -> list[str]:
    values = [
        _normalize_text(item)
        for item in load_json("data/project_role_keywords.json")
        if isinstance(item, str) and item.strip()
    ]
    # Match longer role phrases first.
    return sorted(set(values), key=len, reverse=True)


def _looks_like_section_marker(text: str) -> bool:
    return _normalize_heading(text) in _load_section_markers()


def _looks_like_section_break(text: str) -> bool:
    return _normalize_heading(text) in _load_section_break_markers()


def _to_lines(lines: list[str] | str | None) -> list[str]:
    if lines is None:
        return []

    if isinstance(lines, str):
        return [part.strip() for part in lines.splitlines() if part and part.strip()]

    return [str(part).strip() for part in lines if str(part).strip()]


def _collect_project_section_lines(lines: list[str]) -> list[str]:
    project_lines = []
    in_project_section = False

    for line in lines:
        cleaned = (line or "").strip()
        if not cleaned:
            continue

        if _looks_like_section_marker(cleaned):
            in_project_section = True
            continue

        if in_project_section and _looks_like_section_break(cleaned):
            break

        if in_project_section:
            project_lines.append(cleaned)

    return project_lines


def _extract_project_name(line: str) -> str:
    cleaned = _strip_bullet(line)

    if ":" in cleaned:
        left = cleaned.split(":", 1)[0].strip()
        if left:
            return left

    return cleaned


def _is_title_line(raw_line: str) -> bool:
    cleaned = _strip_bullet(raw_line)
    lowered = _normalize_text(cleaned)

    if not lowered:
        return False

    if lowered.startswith("tools") or lowered.startswith("tool"):
        return False

    if lowered.startswith("role") or lowered.startswith("peran"):
        return False

    words = cleaned.split()
    if len(words) < 2:
        return False

    if ":" in cleaned:
        left = cleaned.split(":", 1)[0].strip()
        left_words = left.split()
        return 1 <= len(left_words) <= 8

    if raw_line.strip().startswith(("-", "*", "•")) and len(words) <= 6:
        if "|" in cleaned or "," in cleaned:
            return False
        return True

    return False


def _extract_roles(lines: list[str]) -> list[str]:
    role_keywords = _load_role_keywords()
    matched = []
    seen = set()

    for line in lines:
        lowered = _normalize_text(line)
        if not lowered:
            continue

        for role in role_keywords:
            if role in seen:
                continue

            if _contains_phrase(lowered, role):
                seen.add(role)
                matched.append(role)

    return matched


def _extract_project_tools(lines: list[str]) -> list[str]:
    if not lines:
        return []

    skills_payload = extract_skills(lines)
    hard_skills = skills_payload.get("hard_skills") if isinstance(skills_payload, dict) else []

    tools = []
    seen = set()
    for skill in hard_skills or []:
        key = _normalize_text(skill)
        if not key or key in seen:
            continue
        seen.add(key)
        tools.append(skill)

    return tools


def _to_public_item(project: dict) -> dict:
    return {
        "nama_project": project.get("nama_project"),
        "tools_yang_digunakan": project.get("tools_yang_digunakan") or [],
        "peran_dalam_projek": project.get("peran_dalam_projek") or [],
    }


def extract_projects(lines: list[str] | str | None) -> list[dict]:
    normalized_lines = _to_lines(lines)
    if not normalized_lines:
        return []

    project_section_lines = _collect_project_section_lines(normalized_lines)
    if not project_section_lines:
        return []

    projects = []
    current = None

    for line in project_section_lines:
        if _is_title_line(line):
            if current:
                projects.append(current)

            current = {
                "nama_project": _extract_project_name(line),
                "raw_lines": [line],
            }
            continue

        if current is None:
            continue

        current["raw_lines"].append(line)

    if current:
        projects.append(current)

    if not projects:
        return []

    final_items = []
    dedupe_name = set()

    for project in projects:
        name = (project.get("nama_project") or "").strip()
        if not name:
            continue

        name_key = _normalize_text(name)
        if name_key in dedupe_name:
            continue

        dedupe_name.add(name_key)

        raw_lines = project.get("raw_lines") or []
        tools = _extract_project_tools(raw_lines)
        roles = _extract_roles(raw_lines)

        final_items.append(_to_public_item({
            "nama_project": name,
            "tools_yang_digunakan": tools,
            "peran_dalam_projek": roles,
        }))

    return final_items


def prewarm_project_resources() -> None:
    _load_section_markers()
    _load_section_break_markers()
    _load_role_keywords()
