import os
import tempfile

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from services.matching_service import MatchingService

router = APIRouter()

MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))


@router.post("/match")
async def match_cv(
    file: UploadFile = File(...),
    job_description: str = Form(default=""),
):
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix != ".pdf":
        raise HTTPException(status_code=400, detail="Only PDF files are supported")

    fd, temp_path = tempfile.mkstemp(prefix="cv_", suffix=".pdf", dir="/tmp")
    try:
        total = 0
        with os.fdopen(fd, "wb") as buffer:
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="File is too large")
                buffer.write(chunk)

        return await run_in_threadpool(MatchingService.match, temp_path, job_description)
    finally:
        await file.close()
        try:
            os.remove(temp_path)
        except FileNotFoundError:
            pass
