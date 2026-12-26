from __future__ import annotations

import unittest
from dataclasses import replace
from http.client import InvalidURL
from unittest.mock import patch

from scripts.career_sites import scan_company_sites
from scripts.models import Observation
from scripts.state import merge_state


def discovery(title: str = "Software Engineer Intern") -> Observation:
    return Observation(
        source_id="jobright-swe-internships",
        source_label="Jobright",
        source_url="https://github.com/jobright-ai/feed",
        external_id="jr-123",
        company="Example, Inc.",
        title=title,
        location="Austin, TX, United States",
        url="https://jobright.ai/jobs/info/jr-123",
        program="internship",
        posted_at="2026-08-15",
        metadata={"company_url": "http://example.com"},
    )


class CareerSiteDiscoveryTests(unittest.TestCase):
    def test_company_site_finds_board_and_exact_direct_job_link(self) -> None:
        home = (
            '<a href="/careers">Careers</a>'
            '<a href="https://jobs.ashbyhq.com/example">Open roles</a>'
        )
        careers = '<a href="https://jobs.ashbyhq.com/example/role-123">Software Engineer Intern</a>'

        def fetch(url: str) -> tuple[str, str]:
            return (url, careers if url.endswith("/careers") else home)

        with patch("scripts.career_sites.get_public_html", side_effect=fetch):
            snapshots, boards, payload, errors = scan_company_sites(
                [discovery()],
                {"sites": []},
                today="2026-08-15",
                limit=1,
                max_workers=1,
            )

        self.assertEqual(errors, {})
        self.assertEqual(boards[0]["key"], "ashby:example")
        self.assertEqual(
            snapshots[0].observations[0].url,
            "https://jobs.ashbyhq.com/example/role-123",
        )
        self.assertEqual(payload["sites"][0]["resolved_roles"], 1)

    def test_invalid_url_isolated_without_missing_previous_roles(self) -> None:
        healthy = discovery()
        broken = replace(
            discovery(),
            company="Broken, Inc.",
            external_id="jr-456",
            url="https://jobright.ai/jobs/info/jr-456",
            metadata={"company_url": "https://broken.example.com/"},
        )
        healthy_job = "https://jobs.ashbyhq.com/example/role-123"
        broken_job = "https://broken.example.com/123"

        def previous_fetch(url: str) -> tuple[str, str]:
            job_url = broken_job if "broken.example.com" in url else healthy_job
            return url, f'<a href="{job_url}">Software Engineer Intern</a>'

        with patch("scripts.career_sites.get_public_html", side_effect=previous_fetch):
            previous_snapshots, _, previous_payload, errors = scan_company_sites(
                [healthy, broken], {"sites": []}, today="2026-08-15", max_workers=2
            )
        self.assertEqual(errors, {})
        self.assertEqual(len(previous_snapshots), 2)
        previous_records = {record["company"]: record for record in previous_payload["sites"]}
        failed_key = previous_records[broken.company]["key"]
        failed_source = f"career-site:{failed_key}"
        previous_jobs = merge_state(
            {"jobs": []},
            [item for snap in previous_snapshots for item in snap.observations],
            complete_sources={snap.source_id for snap in previous_snapshots if snap.complete},
            today="2026-08-15",
        )
        self.assertEqual(len(previous_jobs["jobs"]), 2)

        for fail_homepage in (True, False):
            with self.subTest(fail_homepage=fail_homepage):

                def fetch(url: str, fail_homepage: bool = fail_homepage) -> tuple[str, str]:
                    if "broken.example.com" not in url:
                        return previous_fetch(url)
                    if fail_homepage or url.endswith("/careers"):
                        raise InvalidURL("bad redirect ?token=private\nsecret")
                    return url, '<a href="/careers">Careers</a>'

                with patch("scripts.career_sites.get_public_html", side_effect=fetch):
                    snapshots, boards, payload, errors = scan_company_sites(
                        [healthy, broken],
                        previous_payload,
                        today="2026-08-16",
                        max_workers=2,
                        force=True,
                    )

                self.assertEqual(len(snapshots), 1)
                self.assertEqual(snapshots[0].observations[0].url, healthy_job)
                self.assertEqual([board["key"] for board in boards], ["ashby:example"])
                self.assertEqual(
                    errors, {failed_source: "unexpected InvalidURL while scanning company site"}
                )
                records = {record["company"]: record for record in payload["sites"]}
                self.assertEqual(records[broken.company]["resolved_roles"], 1)
                self.assertEqual(
                    records[broken.company]["boards"], previous_records[broken.company]["boards"]
                )
                self.assertEqual(records[broken.company]["last_scanned"], "2026-08-16")
                self.assertEqual(records[broken.company]["error"], errors[failed_source])

                complete_sources = {snap.source_id for snap in snapshots if snap.complete}
                self.assertNotIn(failed_source, complete_sources)
                jobs = merge_state(
                    previous_jobs,
                    [item for snap in snapshots for item in snap.observations],
                    complete_sources=complete_sources,
                    today="2026-08-16",
                )
                previous_broken_job = next(job for job in jobs["jobs"] if job["url"] == broken_job)
                self.assertEqual(previous_broken_job["status"], "open")
                self.assertEqual(previous_broken_job["missed_runs"], 0)

    def test_ambiguous_identical_titles_do_not_guess_a_direct_link(self) -> None:
        document = (
            '<a href="https://jobs.example.com/a">Software Engineer Intern</a>'
            '<a href="https://jobs.example.com/b">Software Engineer Intern</a>'
        )
        with patch(
            "scripts.career_sites.get_public_html",
            return_value=("https://example.com/", document),
        ):
            snapshots, _, _, _ = scan_company_sites(
                [discovery()],
                {"sites": []},
                today="2026-08-15",
                limit=1,
                max_workers=1,
            )

        self.assertEqual(snapshots[0].observations, ())


if __name__ == "__main__":
    unittest.main()
