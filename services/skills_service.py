import re
import unicodedata
import csv

from rapidfuzz import fuzz, process

from utils.json_loader import load_json
from utils.skills_context_loader import SkillsContextLoader


SKILL_TERMS = SkillsContextLoader.get_skill_concepts()
SKILL_TERMS_SET = set(SKILL_TERMS)


def _load_soft_skill_terms(path="data/soft_skills_list.csv"):
	terms = set()

	with open(path, "r", newline="", encoding="utf-8") as f:
		reader = csv.DictReader(f)
		for row in reader:
			raw = (row.get("skill") or "").strip().lower()
			if raw:
				terms.add(raw)

	return terms


SOFT_SKILL_TERMS = _load_soft_skill_terms()
SOFT_SKILL_TERMS_LIST = sorted(SOFT_SKILL_TERMS)
SKILLS_SECTION_MARKERS = set(load_json("data/skills_section_markers.json"))
SECTION_BREAK_MARKERS = set(load_json("data/skills_section_break_markers.json"))
PROTECTED_TOKENS = set(load_json("data/skills_protected_tokens.json"))
NOISE_TOKENS = set(load_json("data/skills_noise_tokens.json"))

SEPARATOR_PATTERN = re.compile(r"[,;|]+|[\u2022\u2023\u25E6\u2043\u2219\u25CF\u25AA\u25AB\u00B7]+");


def _normalize_text(text):
	text = unicodedata.normalize("NFKC", text or "")
	text = text.replace("\u2013", "-").replace("\u2014", "-")
	text = re.sub(r"\s+", " ", text)
	return text.strip()


def _repair_spaced_letters(text):
	# Repair OCR/PDF artifacts like "P y t h o n" into "Python".
	def _join(match):
		return match.group(0).replace(" ", "")

	return re.sub(r"\b(?:[A-Za-z]\s+){2,}[A-Za-z]\b", _join, text or "")


def _protect_tokens(text):
	protected_map = {}
	out = text
	for i, token in enumerate(PROTECTED_TOKENS):
		placeholder = f"__PROTECTED_{i}__"
		pattern = re.compile(re.escape(token), re.IGNORECASE)
		if pattern.search(out):
			out = pattern.sub(placeholder, out)
			protected_map[placeholder] = token
	return out, protected_map


def _restore_tokens(text, protected_map):
	out = text
	for placeholder, token in protected_map.items():
		out = out.replace(placeholder, token)
	return out


def _looks_like_section_marker(text):
	t = (text or "").strip().lower().rstrip(":")
	return t in SKILLS_SECTION_MARKERS


def _looks_like_section_break(text):
	t = (text or "").strip().lower().rstrip(":")
	return t in SECTION_BREAK_MARKERS


def _split_segments(line):
	line_norm = _normalize_text(_repair_spaced_letters(line)).lower()
	if not line_norm:
		return []

	protected, protected_map = _protect_tokens(line_norm)
	protected = SEPARATOR_PATTERN.sub(" , ", protected)
	protected = re.sub(r"\s+-\s+", " , ", protected)
	protected = re.sub(r"\s+/\s+", " , ", protected)

	# Split long skills lists while keeping tokenized protected patterns.
	parts = [p.strip(" .:-") for p in protected.split(",") if p and p.strip(" .:-")]
	return [_restore_tokens(p, protected_map) for p in parts]


def _word_tokens(text):
	return re.findall(r"[a-z0-9+#.]+", (text or "").lower())


def _is_soft_skill(skill):
	skill_norm = (skill or "").strip().lower()
	if not skill_norm:
		return False

	if skill_norm in SOFT_SKILL_TERMS:
		return True

	best = process.extractOne(
		skill_norm,
		SOFT_SKILL_TERMS_LIST,
		scorer=fuzz.ratio,
		score_cutoff=92,
	)

	return best is not None


def _split_skill_types(skills):
	hard_skills = []
	soft_skills = []

	for skill in skills:
		if _is_soft_skill(skill):
			soft_skills.append(skill)
		else:
			hard_skills.append(skill)

	return hard_skills, soft_skills


def _expand_ngram_candidates(segment, max_n=4):
	tokens = _word_tokens(segment)
	if not tokens:
		return []

	if len(tokens) == 1:
		return [tokens[0]]

	candidates = {" ".join(tokens)}
	limit = min(max_n, len(tokens))

	for n in range(1, limit + 1):
		for i in range(len(tokens) - n + 1):
			ngram = " ".join(tokens[i:i + n]).strip()
			if ngram:
				candidates.add(ngram)

	return list(candidates)


def _extract_candidates(lines):
	candidates = []
	in_skills_section = False

	for line_index, line in enumerate(lines):
		line_text = _normalize_text(line)
		if not line_text:
			continue

		if _looks_like_section_marker(line_text):
			in_skills_section = True
			continue

		if _looks_like_section_break(line_text):
			in_skills_section = False

		segments = _split_segments(line_text)
		if not segments:
			continue

		for segment in segments:
			for phrase in _expand_ngram_candidates(segment):
				candidates.append({
					"line_index": line_index,
					"line_text": line_text,
					"phrase": phrase,
					"in_skills_section": in_skills_section,
				})

	return candidates


def _best_lexical_match(phrase):
	phrase_norm = (phrase or "").strip().lower()
	if not phrase_norm:
		return None

	tokens = _word_tokens(phrase_norm)
	if not tokens:
		return None

	if phrase_norm in SKILL_TERMS_SET:
		return {
			"matched_term": phrase_norm,
			"skill": phrase_norm,
			"lexical_score": 100.0,
		}

	# Single-token phrases are most vulnerable to subset false positives,
	# so only allow near-exact fuzzy matches to single-token skill terms.
	if len(tokens) == 1:
		token = tokens[0]
		best = process.extractOne(
			token,
			SKILL_TERMS,
			scorer=fuzz.ratio,
			score_cutoff=92,
		)
		if not best:
			return None

		matched_term, lexical_score, _ = best
		if len(_word_tokens(matched_term)) != 1:
			return None

		if abs(len(matched_term) - len(token)) > 2:
			return None

		return {
			"matched_term": matched_term,
			"skill": matched_term,
			"lexical_score": float(lexical_score),
		}

	best = process.extractOne(
		phrase_norm,
		SKILL_TERMS,
		scorer=fuzz.token_sort_ratio,
		score_cutoff=78,
	)
	if not best:
		return None

	matched_term, lexical_score, _ = best
	return {
		"matched_term": matched_term,
		"skill": matched_term,
		"lexical_score": float(lexical_score),
	}


def _is_noisy_phrase(phrase):
	tokens = _word_tokens(phrase)
	if not tokens:
		return True

	if all(token in NOISE_TOKENS for token in tokens):
		return True

	# Reject likely year/date artifacts, but keep skill tokens like k8s or c# 8.
	if re.search(r"\b(19\d{2}|20\d{2})\b", phrase):
		return True

	return False


def _score_candidate(candidate, semantic=None):
	phrase = candidate["phrase"]

	if _is_noisy_phrase(phrase):
		return None

	lexical = _best_lexical_match(phrase)
	if semantic is None:
		semantic = SkillsContextLoader.score_text(phrase)

	lexical_score = lexical["lexical_score"] if lexical else 0.0
	skill_score = semantic["skill_score"]
	non_skill_score = semantic["non_skill_score"]
	margin = semantic["margin"]

	section_bonus = 8.0 if candidate["in_skills_section"] else 0.0

	combined_score = (
		0.50 * lexical_score
		+ 0.45 * (skill_score * 100.0)
		- 0.30 * (non_skill_score * 100.0)
		+ section_bonus
	)

	if len(_word_tokens(phrase)) == 1 and len(phrase) <= 2 and lexical_score < 96:
		return None

	if lexical_score < 80 and skill_score < 0.52:
		return None

	if margin < 0.03 and lexical_score < 90:
		return None

	if combined_score < 52:
		return None

	# Keep actual extracted phrase when possible; if lexical match exists,
	# keep matched skill term from CSV without synonym normalization.
	skill_value = lexical["skill"] if lexical else phrase

	# "go" is very ambiguous in narrative lines; accept only stronger signals.
	if skill_value == "go" and lexical_score < 95 and not candidate["in_skills_section"]:
		return None

	return {
		"skill": skill_value,
		"matched_text": phrase,
		"line_index": candidate["line_index"],
		"line_text": candidate["line_text"],
		"scores": {
			"combined": round(float(combined_score), 3),
			"lexical": round(float(lexical_score), 3),
			"semantic_skill": round(float(skill_score), 5),
			"semantic_non_skill": round(float(non_skill_score), 5),
			"margin": round(float(margin), 5),
		},
		"source": "hybrid",
	}


def _deduplicate_scored_candidates(scored):
	best_by_skill = {}

	for item in scored:
		key = item["skill"]
		prev = best_by_skill.get(key)
		if not prev or item["scores"]["combined"] > prev["scores"]["combined"]:
			best_by_skill[key] = item

	deduped = sorted(best_by_skill.values(), key=lambda x: (-x["scores"]["combined"], x["skill"]))
	return _suppress_subskills(deduped)


def _suppress_subskills(items):
	kept = []

	for item in items:
		skill_tokens = set(_word_tokens(item["skill"]))
		if not skill_tokens:
			continue

		should_drop = False
		for other in items:
			if other is item:
				continue

			other_tokens = set(_word_tokens(other["skill"]))
			if len(other_tokens) <= len(skill_tokens):
				continue

			if not skill_tokens.issubset(other_tokens):
				continue

			# Prefer the more specific phrase when scores are close.
			if other["scores"]["combined"] >= item["scores"]["combined"] - 4.0:
				should_drop = True
				break

		if not should_drop:
			kept.append(item)

	return kept


def _extract_skills_from_lines(lines):
	candidates = _extract_candidates(lines)
	if not candidates:
		return []

	# Batch semantic scoring by unique phrase to avoid repeated model inference.
	semantic_by_phrase = {}
	unique_phrases = sorted({
		candidate["phrase"]
		for candidate in candidates
		if not _is_noisy_phrase(candidate["phrase"])
	})
	if unique_phrases:
		semantic_scores = SkillsContextLoader.score_texts(unique_phrases)
		semantic_by_phrase = {
			phrase: score
			for phrase, score in zip(unique_phrases, semantic_scores)
		}

	scored = []
	for candidate in candidates:
		scored_item = _score_candidate(candidate, semantic=semantic_by_phrase.get(candidate["phrase"]))
		if scored_item:
			scored.append(scored_item)

	if not scored:
		return []

	return _deduplicate_scored_candidates(scored)


def _to_lines(text_or_lines):
	if text_or_lines is None:
		return []

	if isinstance(text_or_lines, str):
		return [part.strip() for part in text_or_lines.splitlines() if part and part.strip()]

	return [str(part).strip() for part in text_or_lines if str(part).strip()]


def prewarm_skills_resources() -> None:
	# Warm static resources and embedding cache to reduce first-request latency.
	SkillsContextLoader.get_skill_concepts()
	SkillsContextLoader.get_non_skill_concepts()
	SkillsContextLoader.get_skill_embeddings()
	SkillsContextLoader.get_non_skill_embeddings()
	SkillsContextLoader.get_skill_faiss_index()
	SkillsContextLoader.get_non_skill_faiss_index()


def extract_skills(cv_lines):
	cv_lines = _to_lines(cv_lines)
	cv_details = _extract_skills_from_lines(cv_lines)
	cv_skills = [item["skill"] for item in cv_details]
	hard_cv_skills, soft_cv_skills = _split_skill_types(cv_skills)

	return {
		"hard_skills": hard_cv_skills,
		"soft_skills": soft_cv_skills,
	}
