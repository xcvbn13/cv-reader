from contextlib import asynccontextmanager
from fastapi import FastAPI
from api.routes_match import router as match_router
from api.routes_reference import router as reference_router
from services.project_service import prewarm_project_resources
from services.reference_data_service import prewarm_reference_cache
from services.skills_service import prewarm_skills_resources
from services.summary_profile_service import prewarm_summary_profile_resources
from utils.all_minilm_loader import AllMiniLMService
from utils.edu_context_loader import EduContextLoader
from utils.institution_loader import load_institutions
from utils.job_titles_loader import load_job_titles
from utils.job_context_loader import JobContextLoader
from utils.major_loader import load_majors
from utils.work_context_loader import load_work_context_markers

from utils.month_loader import load_months


@asynccontextmanager
async def lifespan(app: FastAPI):

    # Startup
    prewarm_reference_cache()

    # Warm list loaders used by extraction services.
    load_job_titles()
    load_institutions()
    load_majors()
    load_work_context_markers()
    load_months()
    prewarm_skills_resources()
    prewarm_summary_profile_resources()
    prewarm_project_resources()

    AllMiniLMService.load_model()
    EduContextLoader.get_embeddings_edu_concepts()
    EduContextLoader.get_embeddings_non_edu_concepts()
    JobContextLoader.get_embeddings_job_concepts()
    JobContextLoader.get_embeddings_non_job_concepts()

    yield

    # Shutdown (optional)
    print("Shutting down application")


app = FastAPI(title="CV Matcher API", lifespan=lifespan)

app.include_router(match_router)
app.include_router(reference_router)