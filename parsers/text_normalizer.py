import re
import unicodedata


def normalize_text(text: str) -> str:

    # Unicode normalization
    text = unicodedata.normalize("NFKC", text)

    # Normalize bullet symbols
    bullet_patterns = ["", "", "•", "▪", "◦", "●", "○", "■", "□"]

    for b in bullet_patterns:
        text = text.replace(b, "-")

    # Fix digit spacing
    text = re.sub(r"(\d)\s+(\d)", r"\1\2", text)

    # Fix broken month words
    text = re.sub(r"\b([a-zA-Z])\s+([a-zA-Z]{2,})\b", r"\1\2", text)

    # Section header formatting
    text = re.sub(
        r"(education|work experiences|project/jobs record|skills|training & certification|publication)\s*:\s*-?",
        r"\1:\n",
        text,
        flags=re.IGNORECASE
    )

    # Fix skills header
    text = re.sub(
        r"^skills\s*-\s*",
        "skills\n",
        text,
        flags=re.IGNORECASE | re.MULTILINE
    )

    # Remove control characters
    text = re.sub(r"[\x00-\x09\x0B-\x1F\x7F]", "", text)

    # Normalize excessive newlines
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Trim whitespace
    lines = [line.strip() for line in text.split("\n")]

    text = "\n".join(lines).lower()

    text = re.sub(r"[ï¼âÂ�]", "", text)

    # normalize smart quotes
    text = text.replace("’", "'").replace("‘", "'")

    # remove brackets
    text = re.sub(r"[()]", " ", text)

    return text.strip()