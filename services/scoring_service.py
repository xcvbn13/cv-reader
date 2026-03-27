import numpy as np
from services.resume_job_matcher_service import ResumeJobMatcherService


def compute_similarity(cv_text, jd_text):

    cv_embedding = ResumeJobMatcherService.encode(cv_text)

    jd_embedding = ResumeJobMatcherService.encode(jd_text)

    score = np.dot(cv_embedding, jd_embedding)

    return float(score)