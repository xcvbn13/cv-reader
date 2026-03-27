import json
import numpy as np
from pathlib import Path
from utils.all_minilm_loader import AllMiniLMService

try:
    import faiss
except ImportError:
    faiss = None

CONCEPT_FILE = Path("data/edu_synonyms.json")
CONCEPT_NON_EDU_FILE = Path("data/non_education_concepts.json")


class EduContextLoader:

    _embeddings_edu = None
    _embeddings_non_edu = None
    _edu_faiss_index = None
    _non_edu_faiss_index = None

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
        index = faiss.IndexFlatIP(matrix.shape[1])  # type: ignore[union-attr]
        index.add(matrix)  # type: ignore[union-attr]
        return index

    @classmethod
    def _query_max_similarity(cls, query_embeddings, candidate_embeddings, candidate_index):
        query = cls._as_float32_2d(query_embeddings)
        if candidate_index is not None:
            distances, _ = candidate_index.search(query, 1)
            return float(distances[0, 0])
        candidates = cls._as_float32_2d(candidate_embeddings)
        return float(np.dot(query, candidates.T).max())

    @classmethod
    def get_embeddings_edu_concepts(cls):
        if cls._embeddings_edu is None:
            print("Loading education concepts...")
            with open(CONCEPT_FILE, "r") as f:
                concepts = list(json.load(f).keys())
            print("Encoding education concepts...")
            cls._embeddings_edu = AllMiniLMService.encode(concepts)
        return cls._embeddings_edu

    @classmethod
    def get_embeddings_non_edu_concepts(cls):
        if cls._embeddings_non_edu is None:
            print("Loading non-education concepts...")
            with open(CONCEPT_NON_EDU_FILE, "r") as f:
                concepts = json.load(f)
            print("Encoding non-education concepts...")
            cls._embeddings_non_edu = AllMiniLMService.encode(concepts)
        return cls._embeddings_non_edu

    @classmethod
    def get_edu_faiss_index(cls):
        if cls._edu_faiss_index is None:
            cls._edu_faiss_index = cls._build_faiss_index(cls.get_embeddings_edu_concepts())
        return cls._edu_faiss_index

    @classmethod
    def get_non_edu_faiss_index(cls):
        if cls._non_edu_faiss_index is None:
            cls._non_edu_faiss_index = cls._build_faiss_index(cls.get_embeddings_non_edu_concepts())
        return cls._non_edu_faiss_index

    @classmethod
    def is_relevant(cls, text, threshold=0.4):
        text_embedding = cls._as_float32_2d(AllMiniLMService.encode([text]))

        edu_score = cls._query_max_similarity(
            text_embedding,
            cls.get_embeddings_edu_concepts(),
            cls.get_edu_faiss_index(),
        )
        non_edu_score = cls._query_max_similarity(
            text_embedding,
            cls.get_embeddings_non_edu_concepts(),
            cls.get_non_edu_faiss_index(),
        )

        return edu_score > threshold and edu_score > non_edu_score
