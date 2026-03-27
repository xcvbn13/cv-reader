import json

MONTH_DATA = None
MONTH_VARIANTS = None


def load_months(path="data/months.json"):

    global MONTH_DATA, MONTH_VARIANTS

    if MONTH_VARIANTS:
        return MONTH_VARIANTS

    with open(path) as f:
        MONTH_DATA = json.load(f)["months"]

    MONTH_VARIANTS = {}

    for canonical, variants in MONTH_DATA.items():

        MONTH_VARIANTS[canonical] = canonical

        for v in variants:
            MONTH_VARIANTS[v] = canonical

    return MONTH_VARIANTS