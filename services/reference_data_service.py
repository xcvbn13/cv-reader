import csv
import importlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy import select

from config import REDIS_KEY_PREFIX
from config import REDIS_URL
from database.models import Certification
from database.models import Company
from database.models import Institution
from database.models import JobTitle
from database.models import HardSkill
from database.models import Location
from database.models import Major
from database.models import ProjectRole
from database.models import SoftSkill


DATA_DIR = Path("data")
QUEUE_KEY = f"{REDIS_KEY_PREFIX}:write_queue"
DLQ_KEY = f"{REDIS_KEY_PREFIX}:write_queue_dlq"
SUPPORTED_TYPES = {"institutions", "job_titles", "majors", "locations", "companies", "certifications", "hard_skills", "soft_skills", "project_roles"}
TYPE_TO_FILENAME = {
    "certifications": "certifications_list.csv",
    "companies": "list_company.csv",
    "institutions": "institutions_list.csv",
    "job_titles": "job_titles.csv",
    "majors": "majors_list.csv",
    "locations": "city_list_indonesia.csv",
    "hard_skills": "skills_list.csv",
    "project_roles": "project_role_keywords.csv",
    "soft_skills": "soft_skills_list.csv",
}
TYPE_TO_TABLE_MODEL = {
    "certifications": Certification,
    "companies": Company,
    "hard_skills": HardSkill,
    "institutions": Institution,
    "job_titles": JobTitle,
    "majors": Major,
    "locations": Location,
    "project_roles": ProjectRole,
    "soft_skills": SoftSkill,
}
TYPE_TO_CSV_COLUMN = {
    "certifications": "certification",
    "companies": "company",
    "institutions": "institution",
    "job_titles": "job_title",
    "majors": "major",
    "hard_skills": "skill",
    "project_roles": "role",
    "soft_skills": "skill",
}
CSV_REFERENCE_CACHE: dict[str, list] = {}
CSV_REFERENCE_PATHS: dict[str, str] = {}


def _normalize_location_payload(city: str, province: str) -> dict[str, str] | None:
    cleaned_city = (city or "").strip()
    cleaned_province = (province or "").strip()

    if not cleaned_city or not cleaned_province:
        return None

    return {
        "city": cleaned_city,
        "province": cleaned_province,
    }


def _parse_location_value(value: str) -> dict[str, str] | None:
    raw = (value or "").strip()
    if not raw or "," not in raw:
        return None

    city, province = [part.strip() for part in raw.split(",", 1)]
    return _normalize_location_payload(city, province)


def get_redis_client() -> Any:
    redis_module = importlib.import_module("redis")
    return redis_module.Redis.from_url(REDIS_URL, decode_responses=True)


def normalize_reference_type(reference_type: str) -> str | None:
    if not reference_type:
        return None

    normalized = reference_type.strip().lower()
    if normalized in SUPPORTED_TYPES:
        return normalized

    return None


def get_cache_key(reference_type: str) -> str:
    return f"{REDIS_KEY_PREFIX}:{reference_type}:values"


def _find_best_csv_path(reference_type: str) -> Path | None:
    expected_name = TYPE_TO_FILENAME[reference_type]
    candidate = DATA_DIR / expected_name
    if candidate.exists():
        return candidate

    return None


def _read_values_from_csv(path: Path, reference_type: str) -> list:
    values = []
    seen = set()

    with path.open("r", newline="") as csvfile:
        reader = csv.DictReader(csvfile)
        if not reader.fieldnames:
            return values

        header_index = {name.strip().lower(): name for name in reader.fieldnames}

        if reference_type == "locations":
            city_column = header_index.get("city")
            province_column = header_index.get("province")
            if city_column is None or province_column is None:
                return values

            for row in reader:
                payload = _normalize_location_payload(
                    row.get(city_column) or "",
                    row.get(province_column) or "",
                )
                if not payload:
                    continue

                dedupe_key = (payload["city"].lower(), payload["province"].lower())
                if dedupe_key in seen:
                    continue

                seen.add(dedupe_key)
                values.append(payload)

            return values

        expected_column = TYPE_TO_CSV_COLUMN[reference_type]
        value_column = header_index.get(expected_column)
        if value_column is None:
            return values

        for row in reader:
            raw = (row.get(value_column) or "").strip()
            if not raw:
                continue

            dedupe_key = raw.lower()
            if dedupe_key in seen:
                continue

            seen.add(dedupe_key)
            values.append(raw)

    return values


def _preload_csv_reference_values() -> None:
    # Avoid re-reading CSV files when they are already prewarmed.
    if CSV_REFERENCE_CACHE:
        return

    CSV_REFERENCE_CACHE.clear()
    CSV_REFERENCE_PATHS.clear()

    for reference_type in TYPE_TO_FILENAME:
        csv_path = _find_best_csv_path(reference_type)
        if csv_path is None:
            continue

        values = _read_values_from_csv(csv_path, reference_type)
        CSV_REFERENCE_CACHE[reference_type] = values
        CSV_REFERENCE_PATHS[reference_type] = str(csv_path)

def prewarm_reference_cache() -> dict[str, int]:
    _preload_csv_reference_values()

    warmed_counts: dict[str, int] = {}
    for reference_type in SUPPORTED_TYPES:
        try:
            payload = get_reference_values(reference_type)
            values = payload.get("values") or []
            warmed_counts[reference_type] = len(values)
        except Exception:
            warmed_counts[reference_type] = 0

    return warmed_counts


def _read_values_from_redis(reference_type: str) -> list:
    redis_client = get_redis_client()
    values = list(redis_client.smembers(get_cache_key(reference_type)))

    if reference_type == "locations":
        parsed_values = []
        seen = set()

        for item in values:
            payload = None

            try:
                loaded = json.loads(item)
                if isinstance(loaded, dict):
                    payload = _normalize_location_payload(
                        loaded.get("city") or "",
                        loaded.get("province") or "",
                    )
            except Exception:
                payload = _parse_location_value(item)

            if not payload:
                continue

            dedupe_key = (payload["city"].lower(), payload["province"].lower())
            if dedupe_key in seen:
                continue

            seen.add(dedupe_key)
            parsed_values.append(payload)

        parsed_values.sort(key=lambda entry: (entry["city"].lower(), entry["province"].lower()))
        return parsed_values

    values.sort(key=lambda item: item.lower())
    return values


def _read_values_from_db(reference_type: str) -> list:
    from database.session import SessionLocal

    model = TYPE_TO_TABLE_MODEL[reference_type]

    with SessionLocal() as session:
        if reference_type == "locations":
            rows = session.execute(
                select(model.city, model.province).order_by(func.lower(model.city), func.lower(model.province))
            ).all()

            return [
                {
                    "city": row.city,
                    "province": row.province,
                }
                for row in rows
                if row.city and row.province
            ]

        rows = session.execute(select(model.name).order_by(func.lower(model.name))).scalars().all()

    return [row for row in rows if row]


def get_reference_values(reference_type: str) -> dict:
    normalized_type = normalize_reference_type(reference_type)
    if not normalized_type:
        raise ValueError("Invalid type. Use certifications, companies, institutions, job_titles, majors, locations, hard_skills, soft_skills, or project_roles")

    if normalized_type in CSV_REFERENCE_CACHE:
        return {
            "type": normalized_type,
            "source": "csv",
            "path": CSV_REFERENCE_PATHS.get(normalized_type),
            "values": CSV_REFERENCE_CACHE[normalized_type],
        }

    redis_values = _read_values_from_redis(normalized_type)
    if redis_values:
        return {
            "type": normalized_type,
            "source": "redis",
            "values": redis_values,
        }

    if normalized_type not in TYPE_TO_TABLE_MODEL:
        return {
            "type": normalized_type,
            "source": "none",
            "values": [],
        }

    db_values = _read_values_from_db(normalized_type)
    if db_values:
        redis_client = get_redis_client()
        if normalized_type == "locations":
            redis_payload = [json.dumps(item, sort_keys=True, ensure_ascii=True) for item in db_values]
            redis_client.sadd(get_cache_key(normalized_type), *redis_payload)
        else:
            redis_client.sadd(get_cache_key(normalized_type), *db_values)

    return {
        "type": normalized_type,
        "source": "db",
        "values": db_values,
    }


def enqueue_reference_value(
    reference_type: str,
    value: str = "",
    city: str = "",
    province: str = "",
) -> dict:
    normalized_type = normalize_reference_type(reference_type)
    if not normalized_type:
        raise ValueError("Invalid type. Use certifications, companies, institutions, job_titles, majors, locations, hard_skills, soft_skills, or project_roles")

    if normalized_type not in TYPE_TO_TABLE_MODEL and normalized_type != "locations":
        raise ValueError(f"{normalized_type} is read-only and cannot be enqueued")

    redis_client = get_redis_client()

    if normalized_type == "locations":
        location_payload = _normalize_location_payload(city, province)
        if not location_payload:
            location_payload = _parse_location_value(value)
        if not location_payload:
            raise ValueError("For locations, provide city and province")

        redis_payload = json.dumps(location_payload, sort_keys=True, ensure_ascii=True)
        redis_client.sadd(get_cache_key(normalized_type), redis_payload)

        payload = {
            "type": normalized_type,
            "location": location_payload,
        }
        redis_client.lpush(QUEUE_KEY, json.dumps(payload))

        return {
            "status": "queued",
            "type": normalized_type,
            "location": location_payload,
            "queue": QUEUE_KEY,
        }

    cleaned_value = (value or "").strip()
    if not cleaned_value:
        raise ValueError("value is required")

    # Write to redis first so reads can see fresh values immediately.
    redis_client.sadd(get_cache_key(normalized_type), cleaned_value)

    payload = {
        "type": normalized_type,
        "value": cleaned_value,
    }
    redis_client.lpush(QUEUE_KEY, json.dumps(payload))

    return {
        "status": "queued",
        "type": normalized_type,
        "value": cleaned_value,
        "queue": QUEUE_KEY,
    }


def persist_reference_value(
    reference_type: str,
    value: str = "",
    city: str = "",
    province: str = "",
) -> bool:
    from database.session import SessionLocal

    normalized_type = normalize_reference_type(reference_type)
    if not normalized_type:
        return False

    if normalized_type not in TYPE_TO_TABLE_MODEL:
        return False

    model = TYPE_TO_TABLE_MODEL[normalized_type]

    with SessionLocal() as session:
        if normalized_type == "locations":
            location_payload = _normalize_location_payload(city, province)
            if not location_payload:
                location_payload = _parse_location_value(value)
            if not location_payload:
                return False

            existing = session.execute(
                select(model.id).where(
                    func.lower(model.city) == location_payload["city"].lower(),
                    func.lower(model.province) == location_payload["province"].lower(),
                )
            ).first()

            if existing:
                return False

            session.add(model(city=location_payload["city"], province=location_payload["province"]))
            session.commit()
            return True

        cleaned_value = (value or "").strip()
        if not cleaned_value:
            return False

        existing = session.execute(
            select(model.id).where(func.lower(model.name) == cleaned_value.lower())
        ).first()

        if existing:
            return False

        session.add(model(name=cleaned_value))
        session.commit()

    return True


def pop_queue_item(block_timeout: int = 5) -> dict | None:
    redis_client = get_redis_client()
    payload = redis_client.brpop(QUEUE_KEY, timeout=block_timeout)
    if not payload:
        return None

    data = json.loads(payload[1])
    return {
        "type": data.get("type"),
        "value": data.get("value"),
        "location": data.get("location"),
        "raw": payload[1],
    }


def push_dead_letter(payload: dict, error: str) -> None:
    redis_client = get_redis_client()
    dead_letter_data = {
        "type": payload.get("type"),
        "value": payload.get("value"),
        "location": payload.get("location"),
        "error": error,
        "raw": payload.get("raw"),
    }
    redis_client.lpush(DLQ_KEY, json.dumps(dead_letter_data))


_preload_csv_reference_values()
