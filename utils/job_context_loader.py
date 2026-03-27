import re
import json
import numpy as np
from pathlib import Path
from utils.all_minilm_loader import AllMiniLMService
from utils.job_titles_loader import load_job_titles

CONCEPT_NON_JOB_FILE = Path("data/non_job_concepts.json")

COLLAB_PATTERN = re.compile(
    r"^(?:[-•\s]*)\b("
    r"work with|work closely with|working with|worked with|"
    r"collaborate with|collaborated with|collaborating with|"
    r"coordinate with|coordinated with|coordinating with|"
    r"assist|assisted|assisting|"
    r"support|supported|supporting|"
    r"liaise with|partner with"
    r")\b",
    re.IGNORECASE
)

class JobContextLoader:

    _embeddings_job = None
    _embeddings_non_job = None

    @classmethod
    def get_embeddings_job_concepts(cls):

        if cls._embeddings_job is None:

            print("Loading job concepts...")

            concepts = load_job_titles()

            print("Encoding job concepts...")

            cls._embeddings_job = AllMiniLMService.encode(concepts)

        return cls._embeddings_job
    
    @classmethod
    def get_embeddings_non_job_concepts(cls):

        if cls._embeddings_non_job is None:

            print("Loading non-job concepts...")

            with open(CONCEPT_NON_JOB_FILE, "r") as f:
                concepts = json.load(f)

            print("Encoding non-job concepts...")

            cls._embeddings_non_job = AllMiniLMService.encode(concepts)

        return cls._embeddings_non_job

    @classmethod
    def is_relevant(cls, text, threshold=0.4):

        text_clean = text.strip().lower()

        embeddings_job = cls.get_embeddings_job_concepts()
        embeddings_non_job = cls.get_embeddings_non_job_concepts()

        text_embedding = AllMiniLMService.encode([text_clean]).flatten()

        # cosine similarity
        job_score = np.dot(embeddings_job, text_embedding).max()
        non_job_score = np.dot(embeddings_non_job, text_embedding).max()

        # -----------------------------
        # PRODUCTION HEURISTIC
        # -----------------------------
        if COLLAB_PATTERN.search(text_clean):
            # penalize job score if collaboration pattern detected
            job_score *= 0.5

        

        margin = 0.15

        return job_score > threshold and (job_score - non_job_score) > margin
