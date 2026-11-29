"""Stage 4.1 offline tests: migrations, idempotency and safe online backups."""
from __future__ import annotations
from handlers import storage

import sqlite3
from contextlib import closing
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def fields(**overrides):
    data = {
        "user_id": 41, "username": "example_user", "telegram_name": "Example",
        "client_name": "Example", "contact": "example@example.com",
        "description": "Need a modern NORYVIA landing page",
        "quote_text": "15 000 грн", "quote_market": "UA",
    }
    data.update(overrides)
    return data


class TestStage41(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = storage.DB_FILE
        self.old_backups = storage.BACKUP_DIR
        storage.DB_FILE = Path(self.tmp.name) / "data" / "leads.sqlite3"
        storage.BACKUP_DIR = Path(self.tmp.name) / "backups"

    def tearDown(self):
        storage.DB_FILE = self.old_db
        storage.BACKUP_DIR = self.old_backups
        self.tmp.cleanup()

    def test_idempotent_confirmation_and_separate_forms(self):
        storage.initialize_db()
        id1, first = storage.create_lead_once(
            request_key="form-123", **fields())
        id2, second = storage.create_lead_once(
            request_key="form-123", **fields())
        self.assertEqual(id1, id2)
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(storage.status_counts()["new"], 1)
        id3, third = storage.create_lead_once(
            request_key="form-456", **fields())
        self.assertTrue(third)
        self.assertNotEqual(id1, id3)
        self.assertEqual(storage.status_counts()["new"], 2)

    def test_request_key_cannot_be_reused_by_other_user(self):
        storage.initialize_db()
        storage.create_lead_once(request_key="form-123", **fields())
        with self.assertRaises(sqlite3.IntegrityError):
            storage.create_lead_once(
                request_key="form-123", **fields(user_id=99))

    def test_migrates_old_db_preserves_leads_and_status(self):
        storage.DB_FILE.parent.mkdir(parents=True)
        with closing(sqlite3.connect(storage.DB_FILE)) as connection, connection:
            connection.executescript("""
                CREATE TABLE leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    username TEXT,
                    telegram_name TEXT NOT NULL,
                    client_name TEXT NOT NULL,
                    contact TEXT NOT NULL,
                    description TEXT NOT NULL,
                    quote_text TEXT,
                    quote_market TEXT,
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TEXT NOT NULL DEFAULT
                        (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                );
            """)
            connection.execute("""
                INSERT INTO leads(user_id,telegram_name,client_name,contact,description,status)
                VALUES (41,'old','old','old@example.com','Pre-upgrade client','in_progress')
            """)
        storage.initialize_db()
        storage.initialize_db()  # migration must be idempotent
        prior = storage.get_lead(1)
        self.assertEqual(prior["description"], "Pre-upgrade client")
        self.assertEqual(prior["status"], "in_progress")
        self.assertIsNone(prior["request_key"])
        new_id, created = storage.create_lead_once(
            request_key="new-form", **fields())
        self.assertTrue(created)
        self.assertEqual(new_id, 2)

    def test_backup_and_delete_scrubs_snapshots(self):
        storage.initialize_db()
        storage.create_lead_once(request_key="alice", **fields(user_id=41))
        storage.create_lead_once(request_key="bob", **fields(user_id=77))
        snap = storage.backup_leads()
        self.assertTrue(snap.is_file())
        with closing(sqlite3.connect(snap)) as conn, conn:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM leads").fetchone()[0], 2)
        self.assertEqual(storage.delete_user_leads(41), 1)
        self.assertEqual(storage.scrub_user_from_backups(41), 1)
        with closing(sqlite3.connect(snap)) as conn, conn:
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM leads WHERE user_id=41").fetchone()[0], 0)
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM leads WHERE user_id=77").fetchone()[0], 1)
        self.assertEqual(storage.count_user_leads(77), 1)

    def test_backup_rotation(self):
        storage.initialize_db()
        storage.create_lead_once(request_key="first", **fields())
        for _ in range(5):
            storage.backup_leads(keep=3)
        self.assertLessEqual(
            len(list(storage.BACKUP_DIR.glob("leads_*.sqlite3"))), 3)


if __name__ == "__main__":
    unittest.main()
