import json

WORK_CONTEXT_MARKERS = None


def load_work_context_markers(path="data/work_context_markers.json"):
    global WORK_CONTEXT_MARKERS

    if WORK_CONTEXT_MARKERS:
        return WORK_CONTEXT_MARKERS

    with open(path) as f:
        payload = json.load(f)

    markers = payload.get("markers", [])
    WORK_CONTEXT_MARKERS = {m.strip().lower() for m in markers if isinstance(m, str) and m.strip()}

    return WORK_CONTEXT_MARKERS
