import bisect

import pdfplumber


def _filter_overlapping_spaces(page):
    chars = page.chars or []
    non_spaces = [c for c in chars if c["text"].strip()]
    if not non_spaces:
        return page

    non_spaces.sort(key=lambda c: c["top"])
    tops = [c["top"] for c in non_spaces]
    bad = set()

    for char in chars:
        if char["text"].strip():
            continue

        start = bisect.bisect_left(tops, char["top"] - 4)
        end = bisect.bisect_right(tops, char["top"] + 4)
        for other in non_spaces[start:end]:
            overlap = min(char["x1"], other["x1"]) - max(char["x0"], other["x0"])
            if overlap > 1.0:
                bad.add((char["x0"], char["top"], char["text"]))
                break

    if not bad:
        return page

    return page.filter(
        lambda obj: not (
            obj.get("object_type") == "char"
            and (obj["x0"], obj["top"], obj["text"]) in bad
        )
    )


def _find_column_split(page) -> float | None:
    words = page.extract_words(x_tolerance=1.5, use_text_flow=False, keep_blank_chars=False)
    width = float(page.width or 0)
    if not words or width <= 0:
        return None

    diff = [0] * (int(width) + 2)
    for word in words:
        start = max(0, int(word["x0"]))
        end = min(int(width), int(word["x1"]) + 1)
        if end > start:
            diff[start] += 1
            diff[end] -= 1

    coverage = [0] * (int(width) + 1)
    active = 0
    for x in range(int(width) + 1):
        active += diff[x]
        coverage[x] = active

    min_gap = max(4, int(width * 0.006))
    lo, hi = int(width * 0.15), int(width * 0.85)
    best_start = best_end = None
    run_start = None

    for x in range(lo, hi + 1):
        if coverage[x] == 0:
            if run_start is None:
                run_start = x
        elif run_start is not None:
            if x - run_start >= min_gap and (
                best_start is None or x - run_start > best_end - best_start
            ):
                best_start, best_end = run_start, x
            run_start = None

    if run_start is not None and hi + 1 - run_start >= min_gap:
        if best_start is None or hi + 1 - run_start > best_end - best_start:
            best_start, best_end = run_start, hi + 1

    if best_start is None:
        return None

    left_words = [w for w in words if w["x1"] <= best_start]
    right_words = [w for w in words if w["x0"] >= best_end]
    if len(left_words) < 5 or len(right_words) < 5:
        return None

    left_lines = {}
    for word in left_words:
        line_key = round(word["top"] / 3)
        left_lines.setdefault(line_key, 0)
        left_lines[line_key] += 1
    if left_lines:
        counts = list(left_lines.values())
        average_words = sum(counts) / len(counts)
        short_line_ratio = sum(1 for count in counts if count <= 2) / len(counts)
        if average_words < 3.0 or short_line_ratio > 0.6:
            return None

    return (best_start + best_end) / 2


def _extract_page_text(page) -> str:
    page = _filter_overlapping_spaces(page)
    split = _find_column_split(page)
    if split is None:
        return page.extract_text(x_tolerance=1.5) or ""

    left = page.crop((0, 0, split, page.height)).extract_text(x_tolerance=1.5) or ""
    right = page.crop((split, 0, page.width, page.height)).extract_text(x_tolerance=1.5) or ""
    return "\n".join(part for part in (left, right) if part)


def extract_text_from_pdf(file_path: str) -> str:
    pages = []

    with pdfplumber.open(file_path) as pdf:
        for page in pdf.pages:
            cleaned_page = _filter_overlapping_spaces(page)
            split = _find_column_split(cleaned_page)
            if split is None:
                pages.append((None, None, cleaned_page.extract_text(x_tolerance=1.5) or ""))
                continue

            left = cleaned_page.crop((0, 0, split, cleaned_page.height)).extract_text(x_tolerance=1.5) or ""
            right = cleaned_page.crop((split, 0, cleaned_page.width, cleaned_page.height)).extract_text(x_tolerance=1.5) or ""
            pages.append((left, right, None))

    left_parts = [left for left, _, _ in pages if left]
    right_parts = [right for _, right, _ in pages if right]
    plain_parts = [plain for _, _, plain in pages if plain]
    if left_parts or right_parts:
        return "\n".join(part for part in (left_parts + plain_parts + right_parts) if part)

    return "\n".join(part for part in plain_parts if part)
