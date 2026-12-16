import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from app.config.settings import CONFIG, load_config


def test_invalid_weights(tmp_path):
    path = tmp_path / "config.json"
    categories = [{"name": "Reserve", "percentage_basis_points": 9999}]
    path.write_text(json.dumps({**CONFIG, "categories": categories}))
    with pytest.raises(ValueError, match="10000"):
        load_config(path)


def test_custom_business(tmp_path):
    # Load a separate installation so imports and SQLite stay isolated.
    shutil.copytree(Path(__file__).resolve().parents[1] / "app", tmp_path / "app")
    settings = {
        "business_name": "Example",
        "currency": "USD",
        "boss_phone": "+12025550123",
        "categories": [
            {"name": "Owner's share", "percentage_basis_points": 6000},
            {"name": "Reserve", "percentage_basis_points": 4000},
        ],
    }
    (tmp_path / "config.json").write_text(json.dumps(settings))
    script = """
from app.database.connection import initialize_database
from app.caisse import periods, reports, transactions

initialize_database()
initialize_database()
pid = periods.ouvrir_periode("Week", "2026-12-14", "2026-12-20")
transactions.ajouter_transaction(
    period_id=pid, transaction_date="2026-12-14", transaction_type="ENTREE",
    description="Sale", entry_amount=101,
)
periods.fermer_periode(pid)
report = reports.get_allocation_report(pid)
assert report["business_name"] == "Example"
assert report["currency"] == "USD"
assert report["allocation_count"] == 2
assert report["allocation_total"] == 101
assert report["is_reconciled"] and report["allocation_status"] == "COMPLETE"
assert "boss_phone" not in report
"""
    subprocess.run([sys.executable, "-c", script], cwd=tmp_path, check=True)
