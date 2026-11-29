"""Offline tests for Stage 4 lead persistence; run with python -m unittest discover -s tests."""
from handlers import storage
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class TestLeadStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.previous = storage.DB_FILE
        storage.DB_FILE = Path(self.tmp.name) / "data" / "leads.sqlite3"
        storage.initialize_db()

    def tearDown(self):
        storage.DB_FILE = self.previous
        self.tmp.cleanup()

    def test_create_list_status_delete(self):
        lead_id = storage.create_lead(
            user_id=111, username="tester1", telegram_name="Tester",
            client_name="Test User", contact="test@example.com",
            description="Need a corporate site with a form",
            quote_text="NORYVIA / 15 000 грн", quote_market="UA",
        )
        self.assertEqual(lead_id, 1)
        self.assertEqual(storage.count_recent_by_user(111), 1)
        self.assertEqual(storage.get_lead(lead_id)["quote_market"], "UA")
        self.assertEqual(storage.list_leads("new")[1], 1)
        self.assertTrue(storage.update_status(lead_id, "in_progress"))
        self.assertEqual(storage.list_leads("new")[1], 0)
        self.assertEqual(storage.status_counts()["in_progress"], 1)
        self.assertFalse(storage.update_status(lead_id, "invalid"))
        self.assertEqual(storage.count_user_leads(111), 1)
        self.assertEqual(storage.delete_user_leads(111), 1)
        self.assertIsNone(storage.get_lead(lead_id))

    def test_pagination_and_user_isolation(self):
        for i in range(8):
            storage.create_lead(user_id=i % 2 + 10, username=None,
                                telegram_name="Test", client_name=f"User {i}",
                                contact="test@example.com", description="A sample detailed description",
                                quote_text=None, quote_market=None)
        self.assertEqual(len(storage.list_leads(page=0)[0]), 6)
        self.assertEqual(len(storage.list_leads(page=1)[0]), 2)
        self.assertEqual(storage.count_user_leads(10), 4)
        self.assertEqual(storage.delete_user_leads(10), 4)
        self.assertEqual(storage.list_leads()[1], 4)

    def test_retention_180_days(self):
        lead_id = storage.create_lead(
            user_id=33,
            username=None,
            telegram_name="Test",
            client_name="Tester",
            contact="test@example.com",
            description="Detailed description for testing",
            quote_text=None,
            quote_market=None,
        )
        with storage.db() as conn:
            conn.execute(
                "UPDATE leads SET created_at = '2020-01-01T00:00:00Z' WHERE id = ?", (lead_id,))
        self.assertEqual(storage.prune_old_leads(180), 1)
        self.assertIsNone(storage.get_lead(lead_id))


if __name__ == "__main__":
    unittest.main()
