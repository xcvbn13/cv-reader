from fastapi import APIRouter
from fastapi import HTTPException
from fastapi import Request

from services.reference_data_service import enqueue_reference_value
from services.reference_data_service import get_reference_values


router = APIRouter()


def _as_text(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


@router.get("/reference-data/{reference_type}")
async def read_reference_data(reference_type: str):
    try:
        return get_reference_values(reference_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/reference-data")
async def write_reference_data(request: Request):
    content_type = (request.headers.get("content-type") or "").lower()

    data = {}
    if "application/json" in content_type:
        data = await request.json()
    elif "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        data = dict(form)
    else:
        raise HTTPException(
            status_code=415,
            detail="Unsupported content type. Use application/json or form-data",
        )

    value = _as_text(data.get("value"))
    city = _as_text(data.get("city"))
    province = _as_text(data.get("province"))
    reference_type = _as_text(data.get("type"))

    if not reference_type:
        raise HTTPException(status_code=400, detail="type is required")

    if reference_type.strip().lower() == "locations":
        if not city or not province:
            raise HTTPException(status_code=400, detail="For locations, city and province are required")
    elif not value:
        raise HTTPException(status_code=400, detail="value is required")

    try:
        return enqueue_reference_value(
            reference_type=reference_type,
            value=value,
            city=city,
            province=province,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
