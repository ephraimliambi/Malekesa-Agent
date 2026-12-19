"""Offline recovery drill. All state lives under pytest's temporary directory."""
from contextlib import closing
import hashlib
import shutil
import sqlite3
from unittest.mock import Mock

from PIL import Image

from app.database import connection
from app.caisse import periods, reports
from app.whatsapp import media_worker, messages


def snapshot(source, destination):
    assert source.is_file() and not destination.exists()
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(destination)) as dest:
        src.backup(dest)
        assert dest.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert dest.execute("PRAGMA foreign_key_check").fetchall() == []


def test_restore_and_resume(tmp_path, monkeypatch):
    live = tmp_path / "live"
    backup = tmp_path / "backup"
    restored = tmp_path / "restored"
    for folder in (live, backup, restored):
        folder.mkdir()
    monkeypatch.setattr(connection, "DATABASE_DIR", live)
    monkeypatch.setattr(connection, "DATABASE_PATH", live / "malekesa.db")
    connection.initialize_database()
    period = periods.ouvrir_periode("Drill", "2026-12-14", "2026-12-20")
    original = reports.get_rapport_financier(period)

    sender = "243999123456"
    monkeypatch.setattr(messages, "AUTHORIZED_PHONES", {sender})
    message = messages.parse_message({
        "from": sender, "id": "drill", "type": "image",
        "image": {"id": "123", "mime_type": "image/png"},
    })
    queue = live / "whatsapp_messages.db"
    media_worker.enqueue(message, queue)
    image = live / "fixture.png"
    Image.new("RGB", (20, 10), "white").save(image)
    digest = hashlib.sha256(image.read_bytes()).hexdigest()
    image = image.rename(live / (digest + ".png"))
    with closing(media_worker.connect(queue)) as db:
        db.execute("UPDATE media_jobs SET path=?, stage='parse', due=300", (str(image),))

    for name in ("malekesa.db", "whatsapp_messages.db"):
        snapshot(live / name, backup / name)
        snapshot(backup / name, restored / name)
    shutil.copyfile(image, backup / image.name)
    recovered = restored / image.name
    shutil.copyfile(backup / image.name, recovered)
    assert hashlib.sha256(recovered.read_bytes()).hexdigest() == digest

    monkeypatch.setattr(connection, "DATABASE_DIR", restored)
    monkeypatch.setattr(connection, "DATABASE_PATH", restored / "malekesa.db")
    assert reports.get_rapport_financier(period) == original
    queue = restored / queue.name
    with closing(media_worker.connect(queue)) as db:
        # Recovery host uses a different absolute media directory.
        db.execute("UPDATE media_jobs SET path=? WHERE path=?", (str(recovered), str(image)))
    client = Mock(spec=["send_text_message"])
    client.send_text_message.return_value = {"messages": [{"id": "offline"}]}
    assert not media_worker.run_one(client, queue, restored, now=299)
    assert media_worker.run_one(client, queue, restored, now=300)
    assert media_worker.run_one(client, queue, restored, now=301)
    media_worker.enqueue(message, queue)
    assert not media_worker.run_one(client, queue, restored, now=999)
    client.send_text_message.assert_called_once()
    with closing(media_worker.connect(queue)) as db:
        assert db.execute("SELECT stage FROM media_jobs").fetchone()[0] == "done"
