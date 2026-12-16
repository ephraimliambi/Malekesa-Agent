"""Business settings shared by the ledger and reports."""
import json
from pathlib import Path


def load_config(path: Path) -> dict:
    settings = json.loads(path.read_text(encoding="utf-8"))
    for key in ("business_name", "currency", "boss_phone"):
        if not isinstance(settings.get(key), str) or (key != "boss_phone" and not settings[key].strip()):
            raise ValueError(f"Invalid config field: {key}")
    if settings["currency"] not in ("CDF", "USD"):
        raise ValueError("currency must be CDF or USD")

    categories = settings.get("categories")
    if not isinstance(categories, list) or not categories:
        raise ValueError("categories must be a non-empty list")
    names = set()
    total = 0
    for category in categories:
        name = category["name"]
        points = category["percentage_basis_points"]
        if not isinstance(name, str) or not name.strip() or name.strip() in names:
            raise ValueError("Category names must be non-empty and unique")
        names.add(name.strip())
        if type(points) is not int or points <= 0:
            raise ValueError("Expected positive integer basis points")
        total += points
    if total != 10_000:
        raise ValueError("Category weights must total 10000 basis points")
    return settings


CONFIG = load_config(Path(__file__).resolve().parents[2] / "config.json")
DEFAULT_CURRENCY = CONFIG["currency"]
EXPECTED_ALLOCATION_COUNT = len(CONFIG["categories"])
