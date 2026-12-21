import re
import unicodedata


_EMAIL_INCOMPLETE_RE = re.compile(r"[\w.+-]+@[\w-]+$")
_URL_INCOMPLETE_RE = re.compile(r"(?i)(?:https?://|www\.|linkedin\.com/|github\.com/)\S+$")


def _join_wrapped_links(lines: list[str]) -> list[str]:
    joined = []

    for line in lines:
        stripped = line.strip()
        if joined and stripped:
            previous = joined[-1].rstrip()
            previous_tail = previous.rsplit(None, 1)[-1] if previous else ""
            is_email = bool(_EMAIL_INCOMPLETE_RE.search(previous_tail))
            is_url = bool(_URL_INCOMPLETE_RE.search(previous_tail))
            next_looks_like_continuation = bool(
                re.fullmatch(r"[a-z0-9._/-]+", stripped, flags=re.IGNORECASE)
            )

            if (
                is_email
                and "." not in previous_tail.split("@", 1)[1]
                and re.fullmatch(r"[a-z0-9.-]+", stripped, flags=re.IGNORECASE)
            ):
                joined[-1] = previous + stripped
                continue

            if (
                is_url
                and not previous_tail.endswith("/")
                and next_looks_like_continuation
                and re.search(r"[0-9._/-]", stripped)
            ):
                joined[-1] = previous + stripped
                continue

        joined.append(line)

    return joined


def normalize_text(text: str) -> str:

    # Unicode normalization
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\u00a0", " ")

    # Normalize bullet symbols
    bullet_patterns = ["", "", "•", "▪", "◦", "●", "○", "■", "□"]

    for b in bullet_patterns:
        text = text.replace(b, "-")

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
    lines = _join_wrapped_links(lines)

    text = "\n".join(lines).lower()

    text = re.sub(r"[ï¼âÂ�]", "", text)

    # normalize smart quotes
    text = text.replace("’", "'").replace("‘", "'")

    # remove brackets
    text = re.sub(r"[()]", " ", text)

    return text.strip()
