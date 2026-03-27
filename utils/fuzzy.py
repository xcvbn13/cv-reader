from rapidfuzz import fuzz
import re


def preprocess_text(text):
    # Remove punctuation and normalize text
    return re.sub(r'[^a-zA-Z0-9\s]', '', text.lower())


def fuzzy_contains(keyword, text, threshold=85):
    # keyword = preprocess_text(keyword)
    # text = preprocess_text(text)

    words = text.split()
    window_size = len(keyword.split())

    for i in range(len(words) - window_size + 1):
        chunk = " ".join(words[i:i + window_size])
        score = fuzz.ratio(keyword, chunk)
        if score >= threshold:
            return True

    return False