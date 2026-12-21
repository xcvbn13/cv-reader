import re

from utils.split_line import split_lines


_LINKEDIN_URL_PATTERN = re.compile(
    r"(?i)\b((?:https?://)?(?:[\w-]+\.)?linkedin\.com/[^\s|,;)]*)"
)
_GENERIC_URL_PATTERN = re.compile(
    r"(?i)\b((?:https?://)?(?:www\.)?[a-z0-9][a-z0-9.-]*\.(?:com|org|net|io|id|co|dev|app|me|ai|tech|info|xyz|site|page)(?:/[^\s|,;)]*)?)"
)
_EMAIL_PATTERN = re.compile(r"(?i)[\w.+-]+@[\w.-]+")
_PORTFOLIO_HINT_DOMAINS = (
    "github.io",
    "gitlab.io",
    "behance.net",
    "dribbble.com",
    "medium.com",
    "dev.to",
    "notion.site",
    "netlify.app",
    "vercel.app",
)


def _clean_url(url: str) -> str:
    cleaned = (url or "").strip().strip(".,;:!?)]}>")
    if not cleaned:
        return ""

    if not cleaned.lower().startswith(("http://", "https://")):
        cleaned = f"https://{cleaned}"

    return cleaned


def _extract_domain(url: str) -> str:
    candidate = (url or "").lower()
    candidate = re.sub(r"^https?://", "", candidate)
    return candidate.split("/", 1)[0].removeprefix("www.")


def extract_linkedin_url(lines: list[str]) -> str | None:
    for line in lines:
        match = _LINKEDIN_URL_PATTERN.search(line or "")
        if not match:
            continue

        linkedin_url = _clean_url(match.group(1))
        if linkedin_url:
            return linkedin_url

    return None


def extract_portfolio_url(lines: list[str]) -> str | None:
    candidates = []

    for line in lines:
        cleaned_line = _EMAIL_PATTERN.sub(" ", line or "")
        lowered = cleaned_line.lower()
        urls = _GENERIC_URL_PATTERN.findall(cleaned_line)

        for raw_url in urls:
            normalized_url = _clean_url(raw_url)
            if not normalized_url:
                continue

            domain = _extract_domain(normalized_url)
            if not domain or "linkedin.com" in domain:
                continue

            # Prefer URLs from lines that explicitly mention portfolio/personal website.
            if any(token in lowered for token in ("portfolio", "personal site", "website", "site web")):
                return normalized_url

            if any(domain.endswith(hint_domain) for hint_domain in _PORTFOLIO_HINT_DOMAINS):
                return normalized_url

            candidates.append(normalized_url)

    return candidates[0] if candidates else None


def extract_contact_links(cv_text: str) -> dict:
    lines = split_lines(cv_text)

    return {
        "linkedin_url": extract_linkedin_url(lines),
        "portfolio_url": extract_portfolio_url(lines),
    }
