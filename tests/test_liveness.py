from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import patch

from scripts.boards import RateGate
from scripts.liveness import verify_workday_jobs, workday_posting_api_url
from scripts.net import RequestError

HOST = "https://acme.wd5.myworkdayjobs.com"
REMOVED = b'{"errorCode":"S22","httpStatus":403,"message":"permission denied"}'


def job(identifier: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": identifier,
        "status": "open",
        "url": f"{HOST}/en-US/Careers/job/Austin/Intern_{identifier}",
        **extra,
    }


def verify(jobs: list[dict[str, Any]], responses: dict[str, Any], **kwargs: Any) -> Any:
    def fake(url: str) -> Any:
        response = responses[url.rsplit("_", 1)[-1]]
        if isinstance(response, Exception):
            raise response
        return response

    options: dict[str, Any] = {"observed_ids": set(), "today": "2026-12-26", "gate": RateGate()}
    with patch("scripts.liveness.get_json", side_effect=fake):
        return verify_workday_jobs(jobs, **{**options, **kwargs})


class LivenessTests(unittest.TestCase):
    def test_public_url_maps_to_posting_api(self) -> None:
        expected = f"{HOST}/wday/cxs/acme/Careers/job/Austin/Intern_R1"
        for suffix in ("", "/apply"):
            self.assertEqual(
                workday_posting_api_url(f"{HOST}/en-US/Careers/job/Austin/Intern_R1{suffix}"),
                expected,
            )
        self.assertIsNone(workday_posting_api_url(f"{HOST}/Careers"))
        self.assertIsNone(workday_posting_api_url("https://jobs.lever.co/acme/1"))

    def test_only_workday_removal_errors_count_as_gone(self) -> None:
        responses = {
            "live": {"jobPostingInfo": {"title": "Intern"}},
            "removed": RequestError("x", status=403, body=REMOVED),
            "firewall": RequestError("x", status=403, body=b"<html>blocked</html>"),
            "limited": RequestError("x", status=429, body=b"<html>slow down</html>"),
            "offline": RequestError("x"),
        }
        live, gone = verify([job(name) for name in responses], responses)
        self.assertEqual(live, {"live"})
        self.assertEqual(gone, {"removed"})

    def test_observed_closed_and_already_checked_jobs_are_skipped(self) -> None:
        jobs = [
            job("seen"),
            job("closed", status="closed"),
            job("checked", link_checked="2026-12-26"),
        ]
        self.assertEqual(verify(jobs, {}, observed_ids={"seen"}), (set(), set()))

    def test_least_recently_checked_jobs_go_first(self) -> None:
        jobs = [job("a", link_checked="2026-12-20"), job("b", link_checked="2026-12-01"), job("c")]
        ok: dict[str, Any] = {"jobPostingInfo": {}}
        live, _ = verify(jobs, {"a": ok, "b": ok, "c": ok}, limit=2)
        self.assertEqual(live, {"b", "c"})

    def test_everything_missing_at_once_is_not_believed(self) -> None:
        jobs = [job(str(index)) for index in range(20)]
        removed = {str(index): RequestError("x", status=403, body=REMOVED) for index in range(20)}
        self.assertEqual(verify(jobs, removed), (set(), set()))


if __name__ == "__main__":
    unittest.main()
