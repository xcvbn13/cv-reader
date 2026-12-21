import re
from functools import lru_cache

import numpy as np

from services.reference_data_service import get_reference_values
from services.skills_service import extract_skills
from utils.all_minilm_loader import AllMiniLMService
from utils.json_loader import load_json


_SEMANTIC_EMBEDDINGS_CACHE = None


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


def _max_similarity(text_embedding, prototype_embeddings) -> float:
    if prototype_embeddings is None or len(prototype_embeddings) == 0:
        return 0.0
    matrix = np.asarray(prototype_embeddings, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    return float(np.max(np.dot(matrix, text_embedding)))


def _is_heading_match(text: str, marker: str) -> bool:
    heading = _normalize_heading(text)
    marker_norm = _normalize_heading(marker)
    if not heading or not marker_norm:
        return False
    if heading == marker_norm:
        return True
    if heading.startswith(marker_norm + " "):
        remainder = heading[len(marker_norm) + 1:].strip()
        return not any(ch.isalnum() for ch in remainder)
    return False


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
    try:
        payload = get_reference_values("project_roles")
        values = payload.get("values") or []
    except Exception:
        values = []

    normalized_values = [
        _normalize_text(item)
        for item in values
        if isinstance(item, str) and item.strip()
    ]

    # Match longer role phrases first.
    return sorted(set(normalized_values), key=len, reverse=True)


@lru_cache(maxsize=1)
def _load_section_semantic_prototypes() -> dict:
    payload = load_json("data/project_section_semantic_prototypes.json")
    if not isinstance(payload, dict):
        return {"project": [], "break": []}

    project_raw = payload.get("project")
    break_raw = payload.get("break")
    project_values = project_raw if isinstance(project_raw, list) else []
    break_values = break_raw if isinstance(break_raw, list) else []
    project_terms = [_normalize_heading(item) for item in project_values if isinstance(item, str) and item.strip()]
    break_terms = [_normalize_heading(item) for item in break_values if isinstance(item, str) and item.strip()]
    return {
        "project": sorted(set(project_terms)),
        "break": sorted(set(break_terms)),
    }


@lru_cache(maxsize=1)
def _load_action_verbs() -> set[str]:
    values = load_json("data/project_action_verbs.json")
    if not isinstance(values, list):
        return set()
    return {
        _normalize_text(item)
        for item in values
        if isinstance(item, str) and item.strip()
    }


def _build_semantic_embeddings() -> dict:
    prototype_payload = _load_section_semantic_prototypes()
    project_terms = prototype_payload.get("project") or []
    break_terms = prototype_payload.get("break") or []

    project_embeddings = AllMiniLMService.encode(project_terms) if project_terms else []
    break_embeddings = AllMiniLMService.encode(break_terms) if break_terms else []
    return {
        "project": project_embeddings,
        "break": break_embeddings,
    }


def _load_semantic_embeddings() -> dict | None:
    return _SEMANTIC_EMBEDDINGS_CACHE


def _semantic_heading_eligible(text: str) -> bool:
    normalized = _normalize_heading(text)
    if not normalized:
        return False
    if text.strip().startswith(("-", "*", "\u2022")):
        return False
    if ":" in normalized:
        return False
    if any(ch.isdigit() for ch in normalized):
        return False
    if re.search(r"[.,;:&/()]", normalized):
        return False
    return 2 <= len(normalized.split()) <= 5


def _looks_like_section_marker(text: str) -> bool:
    if any(_is_heading_match(text, marker) for marker in _load_section_markers()):
        return True

    normalized = _normalize_heading(text)
    if not normalized or not _semantic_heading_eligible(text):
        return False

    semantic_embeddings = _load_semantic_embeddings()
    if not semantic_embeddings:
        return False

    text_embedding = AllMiniLMService.encode([normalized])[0]
    project_score = _max_similarity(text_embedding, semantic_embeddings.get("project"))
    break_score = _max_similarity(text_embedding, semantic_embeddings.get("break"))
    return project_score >= 0.46 and (project_score - break_score) >= 0.04


def _looks_like_section_break(text: str) -> bool:
    if any(_is_heading_match(text, marker) for marker in _load_section_break_markers()):
        return True

    normalized = _normalize_heading(text)
    if not normalized or not _semantic_heading_eligible(text):
        return False

    semantic_embeddings = _load_semantic_embeddings()
    if not semantic_embeddings:
        return False

    text_embedding = AllMiniLMService.encode([normalized])[0]
    project_score = _max_similarity(text_embedding, semantic_embeddings.get("project"))
    break_score = _max_similarity(text_embedding, semantic_embeddings.get("break"))
    return break_score >= 0.46 and (break_score - project_score) >= 0.03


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
        left, right = cleaned.split(":", 1)
        left = left.strip()
        right = right.strip()
        if re.fullmatch(r"(?:19|20)\d{2}", left) and right:
            cleaned = right
        elif left:
            return left

    return re.sub(r"\s+", " ", cleaned).strip(" ,;:-")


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
    if ":" in cleaned:
        left = cleaned.split(":", 1)[0].strip()
        left_words = left.split()
        return 1 <= len(left_words) <= 8

    if len(words) < 2:
        return False

    if raw_line.strip().startswith(("-", "*", "•")) and len(words) <= 6:
        if "|" in cleaned or "," in cleaned:
            return False
        return True

    return False


def _title_score(raw_line: str) -> float:
    cleaned = _strip_bullet(raw_line)
    lowered = _normalize_text(cleaned)
    if not lowered:
        return 0.0

    words = cleaned.split()
    score = 0.0

    if ":" in cleaned:
        left = cleaned.split(":", 1)[0].strip()
        left_words = left.split()
        if 1 <= len(left_words) <= 8:
            score += 0.65

    if raw_line.strip().startswith(("-", "*", "•")) and 2 <= len(words) <= 8:
        score += 0.25

    if "|" in cleaned or "," in cleaned:
        score -= 0.25

    if lowered.startswith("tools") or lowered.startswith("tool"):
        score -= 0.50
    if lowered.startswith("role") or lowered.startswith("peran"):
        score -= 0.50

    action_verbs = _load_action_verbs()
    first_word = lowered.split(" ", 1)[0]
    if first_word in action_verbs:
        score -= 0.35

    if _is_title_line(raw_line):
        score += 0.25

    return float(max(0.0, min(score, 1.0)))


def _content_score(raw_line: str) -> float:
    cleaned = _strip_bullet(raw_line)
    lowered = _normalize_text(cleaned)
    if not lowered:
        return 0.0

    score = 0.0
    if raw_line.strip().startswith(("-", "*", "•")):
        score += 0.25

    if len(cleaned.split()) >= 5:
        score += 0.20

    for role in _load_role_keywords():
        if _contains_phrase(lowered, role):
            score += 0.35
            break

    action_verbs = _load_action_verbs()
    first_word = lowered.split(" ", 1)[0]
    if first_word in action_verbs:
        score += 0.25

    return float(max(0.0, min(score, 1.0)))


def _label_project_lines(project_section_lines: list[str]) -> list[dict]:
    if not project_section_lines:
        return []

    labels = []
    in_project = False

    for line in project_section_lines:
        t_score = _title_score(line)
        c_score = _content_score(line)
        label = "O"

        if t_score >= 0.55:
            label = "B"
            in_project = True
        elif in_project and c_score >= 0.20:
            label = "I"
        elif in_project and t_score >= 0.35 and c_score >= 0.15:
            label = "I"
        else:
            in_project = False

        labels.append({
            "line": line,
            "label": label,
            "title_score": round(t_score, 4),
            "content_score": round(c_score, 4),
        })

    if not any(item["label"] == "B" for item in labels):
        labels[0]["label"] = "B"
        for idx in range(1, len(labels)):
            if labels[idx]["label"] == "O":
                labels[idx]["label"] = "I"

    return labels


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

    labeled_lines = _label_project_lines(project_section_lines)
    projects = []
    current = None

    for item in labeled_lines:
        line = item["line"]
        label = item["label"]

        if label == "B":
            if current:
                projects.append(current)

            current = {
                "nama_project": _extract_project_name(line),
                "raw_lines": [line],
                "confidence": item["title_score"],
            }
            continue

        if label == "I" and current is not None:
            current["raw_lines"].append(line)
            current["confidence"] = max(current["confidence"], item["content_score"])

    if current:
        projects.append(current)

    if not projects and project_section_lines:
        projects = [{
            "nama_project": _extract_project_name(project_section_lines[0]),
            "raw_lines": project_section_lines,
            "confidence": 0.2,
        }]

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
    global _SEMANTIC_EMBEDDINGS_CACHE

    _load_section_markers()
    _load_section_break_markers()
    _load_role_keywords()
    _load_action_verbs()
    _load_section_semantic_prototypes()
    _SEMANTIC_EMBEDDINGS_CACHE = _build_semantic_embeddings()
