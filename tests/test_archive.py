from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.archive import save_archive, split_closed_jobs


class ArchiveTests(unittest.TestCase):
    def test_only_long_closed_roles_leave_the_live_database(self) -> None:
        jobs = [
            {"id": "open", "status": "open", "closed_at": None},
            {"id": "recent", "status": "closed", "closed_at": "2026-12-20"},
            {"id": "old", "status": "closed", "closed_at": "2026-10-02"},
        ]
        live, archived = split_closed_jobs({"schema_version": 2, "jobs": jobs}, today="2026-12-26")
        self.assertEqual([job["id"] for job in live["jobs"]], ["open", "recent"])
        self.assertEqual(live["schema_version"], 2)
        self.assertEqual(archived, {"2026-10": [jobs[2]]})

    def test_archive_files_accumulate_without_duplicates(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            save_archive(root, {"2026-10": [{"id": "b", "title": "old"}, {"id": "a"}]})
            save_archive(root, {"2026-10": [{"id": "b", "title": "new"}, {"id": "c"}]})
            lines = (root / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
        records = [json.loads(line) for line in lines]
        self.assertEqual([record["id"] for record in records], ["a", "b", "c"])
        self.assertEqual(records[1]["title"], "new")


if __name__ == "__main__":
    unittest.main()
