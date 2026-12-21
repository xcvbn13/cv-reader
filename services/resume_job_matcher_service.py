import os
from pathlib import Path
import torch
from sentence_transformers import SentenceTransformer

MODEL_NAME = "anass1209/resume-job-matcher-all-MiniLM-L6-v2"
MODEL_DIR = Path("models") / MODEL_NAME


class ResumeJobMatcherService:

    _model = None

    @classmethod
    def load_model(cls):

        if cls._model is None:

            torch.set_num_threads(int(os.getenv("TORCH_NUM_THREADS", os.getenv("OMP_NUM_THREADS", "2"))))

            if MODEL_DIR.exists():
                print(f"Loading model from {MODEL_DIR}")
                cls._model = SentenceTransformer(str(MODEL_DIR), device="cpu")

            else:
                print(f"Downloading model {MODEL_NAME}")
                cls._model = SentenceTransformer(MODEL_NAME, device="cpu")

                MODEL_DIR.parent.mkdir(parents=True, exist_ok=True)
                cls._model.save(str(MODEL_DIR))

        return cls._model

    @classmethod
    def encode(cls, texts):

        model = cls.load_model()

        return model.encode(
            texts,
            normalize_embeddings=True
        )