"""Steps that need data/study.db must stop with a clear message and never create an empty database."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from umwi import db


class DbGuard(unittest.TestCase):
    def test_missing_db_exits_without_creating_it(self):
        with tempfile.TemporaryDirectory() as d:
            missing = Path(d) / "data" / "study.db"
            with mock.patch.object(db, "DB", missing):
                for fn in (db.connect, db.open_existing):
                    with self.assertRaises(SystemExit) as e:
                        fn()
                    self.assertNotEqual(e.exception.code, 0)
                self.assertFalse(missing.exists())
                self.assertFalse(missing.parent.exists())

    def test_message(self):
        self.assertIn("data/study.db not found: run phase1, phase2 and phase2b with your own key first", db.MISSING_DB)
        self.assertIn("this costs credits and gives a new snapshot", db.MISSING_DB)


if __name__ == "__main__":
    unittest.main()
