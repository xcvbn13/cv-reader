import json
import csv
import numpy as np
from pathlib import Path

from utils.all_minilm_loader import AllMiniLMService

try:
    import faiss
except ImportError:
    faiss = None


SKILL_LIST_CSV = Path("data/skills_list.csv")
NON_SKILL_FILE = Path("data/non_skill_concepts.json")


class SkillsContextLoader:

    _skill_concepts = None
    _non_skill_concepts = None
    _skill_embeddings = None
    _non_skill_embeddings = None
    _skill_faiss_index = None
    _non_skill_faiss_index = None

    @staticmethod
    def _load_terms_from_csv(path):
        terms = []
        seen = set()

        with open(path, "r", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                return terms

            header_map = {col.strip().lower(): idx for idx, col in enumerate(header)}
            # Support historical and preprocessed schemas.
            value_idx = header_map.get("job_skill")
            if value_idx is None:
                value_idx = header_map.get("skill")
            if value_idx is None:
                return terms

            for row in reader:
                if value_idx >= len(row):
                    continue

                value = row[value_idx].strip().lower()
                if value and value not in seen:
                    seen.add(value)
                    terms.append(value)

        return terms

    @staticmethod
    def _as_float32_2d(embeddings):
        matrix = np.ascontiguousarray(embeddings, dtype=np.float32)
        if matrix.ndim == 1:
            matrix = matrix.reshape(1, -1)
        return np.ascontiguousarray(matrix)

    @classmethod
    def _build_faiss_index(cls, embeddings):
        if faiss is None:
            return None

        matrix = cls._as_float32_2d(embeddings)
        # Avoid building invalid FAISS index when no candidate vectors are available.
        if matrix.shape[0] == 0 or matrix.shape[1] == 0:
            return None
        dim = matrix.shape[1]
        index = faiss.IndexFlatIP(dim)  # type: ignore[union-attr]
        index.add(matrix)  # type: ignore[union-attr]
        return index

    @classmethod
    def _query_max_similarity(cls, query_embeddings, candidate_embeddings, candidate_index):
        query = cls._as_float32_2d(query_embeddings)
        candidates = cls._as_float32_2d(candidate_embeddings)

        if candidates.shape[0] == 0 or candidates.shape[1] == 0:
            return np.zeros(query.shape[0], dtype=np.float32)

        if candidate_index is not None:
            distances, _ = candidate_index.search(query, 1)
            return distances[:, 0]

        return np.max(np.dot(query, candidates.T), axis=1)

    @classmethod
    def get_skill_concepts(cls):
        if cls._skill_concepts is None:
            cls._skill_concepts = cls._load_terms_from_csv(SKILL_LIST_CSV)

        return cls._skill_concepts

    @classmethod
    def get_non_skill_concepts(cls):
        if cls._non_skill_concepts is None:
            with open(NON_SKILL_FILE, "r") as f:
                concepts = json.load(f)

            cls._non_skill_concepts = [c.strip().lower() for c in concepts if c and c.strip()]

        return cls._non_skill_concepts

    @classmethod
    def get_skill_embeddings(cls):
        if cls._skill_embeddings is None:
            concepts = cls.get_skill_concepts()
            cls._skill_embeddings = AllMiniLMService.encode(concepts)

        return cls._skill_embeddings

    @classmethod
    def get_non_skill_embeddings(cls):
        if cls._non_skill_embeddings is None:
            concepts = cls.get_non_skill_concepts()
            cls._non_skill_embeddings = AllMiniLMService.encode(concepts)

        return cls._non_skill_embeddings

    @classmethod
    def get_skill_faiss_index(cls):
        if cls._skill_faiss_index is None:
            cls._skill_faiss_index = cls._build_faiss_index(cls.get_skill_embeddings())
        return cls._skill_faiss_index

    @classmethod
    def get_non_skill_faiss_index(cls):
        if cls._non_skill_faiss_index is None:
            cls._non_skill_faiss_index = cls._build_faiss_index(cls.get_non_skill_embeddings())
        return cls._non_skill_faiss_index

    @classmethod
    def score_text(cls, text):
        text_norm = (text or "").strip().lower()
        if not text_norm:
            return {
                "skill_score": 0.0,
                "non_skill_score": 0.0,
                "margin": 0.0,
            }

        text_embedding = cls._as_float32_2d(AllMiniLMService.encode([text_norm]))
        skill_score = float(
            cls._query_max_similarity(
                text_embedding,
                cls.get_skill_embeddings(),
                cls.get_skill_faiss_index(),
            )[0]
        )
        non_skill_score = float(
            cls._query_max_similarity(
                text_embedding,
                cls.get_non_skill_embeddings(),
                cls.get_non_skill_faiss_index(),
            )[0]
        )

        return {
            "skill_score": skill_score,
            "non_skill_score": non_skill_score,
            "margin": skill_score - non_skill_score,
        }

    @classmethod
    def score_texts(cls, texts):
        texts_norm = [(text or "").strip().lower() for text in (texts or [])]
        if not texts_norm:
            return []

        embeddings = cls._as_float32_2d(AllMiniLMService.encode(texts_norm))
        skill_embeddings = cls.get_skill_embeddings()
        non_skill_embeddings = cls.get_non_skill_embeddings()
        skill_index = cls.get_skill_faiss_index()
        non_skill_index = cls.get_non_skill_faiss_index()

        skill_scores = cls._query_max_similarity(embeddings, skill_embeddings, skill_index)
        non_skill_scores = cls._query_max_similarity(embeddings, non_skill_embeddings, non_skill_index)

        results = []
        for idx, text_norm in enumerate(texts_norm):
            if not text_norm:
                results.append({
                    "skill_score": 0.0,
                    "non_skill_score": 0.0,
                    "margin": 0.0,
                })
                continue

            skill_score = float(skill_scores[idx])
            non_skill_score = float(non_skill_scores[idx])
            results.append({
                "skill_score": skill_score,
                "non_skill_score": non_skill_score,
                "margin": skill_score - non_skill_score,
            })

        return results

    @classmethod
    def is_relevant(cls, text, threshold=0.40, margin=0.05):
        scores = cls.score_text(text)
        return scores["skill_score"] > threshold and scores["margin"] > margin
