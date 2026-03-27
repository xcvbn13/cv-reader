from fastapi import APIRouter, UploadFile, File, Form
import shutil

from services.matching_service import MatchingService

router = APIRouter()


@router.post("/match")
async def match_cv(
    file: UploadFile = File(...),
    job_description: str = Form(default=""),
):

    temp_path = f"/tmp/{file.filename}"

    with open(temp_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    result = MatchingService.match(temp_path, job_description)

    return result