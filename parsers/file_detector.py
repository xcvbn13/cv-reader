from pathlib import Path


def detect_file_type(file_path: str) -> str:
    suffix = Path(file_path).suffix.lower()

    if suffix == ".pdf":
        return "pdf"
    elif suffix in [".docx"]:
        return "docx"
    elif suffix in [".jpg", ".jpeg", ".png"]:
        return "image"
    else:
        return "unknown"