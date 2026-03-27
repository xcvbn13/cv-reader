import time

from services.reference_data_service import pop_queue_item
from services.reference_data_service import persist_reference_value
from services.reference_data_service import push_dead_letter


def run_worker() -> None:
    print("reference_sync_worker started")

    while True:
        item = pop_queue_item(block_timeout=5)
        if not item:
            continue

        reference_type = item.get("type")
        value = item.get("value")
        location = item.get("location")

        if not isinstance(reference_type, str):
            push_dead_letter(item, "invalid payload: missing type")
            continue

        if reference_type == "locations":
            if not isinstance(location, dict):
                if isinstance(value, str) and "," in value:
                    city_part, province_part = [part.strip() for part in value.split(",", 1)]
                    location = {
                        "city": city_part,
                        "province": province_part,
                    }
                else:
                    push_dead_letter(item, "invalid payload: locations require location object")
                    continue

            city = (location.get("city") or "").strip()
            province = (location.get("province") or "").strip()
            if not city or not province:
                push_dead_letter(item, "invalid payload: locations require city and province")
                continue
        elif not isinstance(value, str):
            push_dead_letter(item, "invalid payload: missing value")
            continue

        try:
            if reference_type == "locations":
                city = (location.get("city") or "").strip()
                province = (location.get("province") or "").strip()
                is_inserted = persist_reference_value(reference_type, city=city, province=province)
            else:
                is_inserted = persist_reference_value(reference_type, value=value)

            action = "inserted" if is_inserted else "skipped"
            if reference_type == "locations":
                print(f"worker {action}: type={reference_type} city={city} province={province}")
            else:
                print(f"worker {action}: type={reference_type} value={value}")
        except Exception as exc:
            push_dead_letter(item, str(exc))
            if reference_type == "locations":
                print(f"worker error: type={reference_type} location={location} error={exc}")
            else:
                print(f"worker error: type={reference_type} value={value} error={exc}")
            time.sleep(1)


if __name__ == "__main__":
    run_worker()
