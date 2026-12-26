from __future__ import annotations

import io
import unittest
from email.message import Message
from http.client import IncompleteRead, InvalidURL
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from scripts.net import (
    RequestError,
    _validated_network_url,
    _validated_public_url,
    get_json,
    get_public_html,
)

API = "https://api.lever.co/v0/postings/example"


def http_error(status: int, headers: dict[str, str] | None = None, body: bytes = b"") -> HTTPError:
    message = Message()
    for key, value in (headers or {}).items():
        message[key] = value
    return HTTPError(API, status, "error", message, io.BytesIO(body))


def response(url: str, body: bytes) -> MagicMock:
    result = MagicMock()
    result.__enter__.return_value.read.return_value = body
    result.__enter__.return_value.geturl.return_value = url
    return result


class NetworkBoundaryTests(unittest.TestCase):
    def test_allows_only_fixed_feed_and_ats_api_hosts(self) -> None:
        allowed = (
            "https://raw.githubusercontent.com/example/repository/main/jobs.json",
            "https://boards-api.greenhouse.io/v1/boards/example/jobs",
            "https://api.lever.co/v0/postings/example?mode=json",
            "https://api.ashbyhq.com/posting-api/job-board/example",
            "https://api.smartrecruiters.com/v1/companies/example/postings",
            "https://apply.workable.com/example/jobs.md",
            "https://example.bamboohr.com/careers/list",
            "https://example.fa.us2.oraclecloud.com/hcmRestApi/resources/latest/jobs",
            "https://example.wd5.myworkdayjobs.com/wday/cxs/example/careers/jobs",
        )
        for url in allowed:
            with self.subTest(url=url):
                self.assertEqual(_validated_network_url(url), url)

    def test_rejects_cross_origin_private_and_credentialed_requests(self) -> None:
        rejected = (
            "http://raw.githubusercontent.com/example/repository/main/jobs.json",
            "https://raw.githubusercontent.com.evil.example/jobs.json",
            "https://user:password@raw.githubusercontent.com/jobs.json",
            "https://127.0.0.1/latest/meta-data",
            "https://example.wd5.myworkdayjobs.com:8443/jobs",
        )
        for url in rejected:
            with self.subTest(url=url), self.assertRaises(ValueError):
                _validated_network_url(url)

    def test_public_company_pages_require_globally_routable_dns(self) -> None:
        with patch(
            "scripts.net.socket.getaddrinfo",
            return_value=[(2, 1, 6, "", ("93.184.216.34", 443))],
        ):
            self.assertEqual(
                _validated_public_url("https://careers.example.com/jobs"),
                "https://careers.example.com/jobs",
            )
        with (
            patch(
                "scripts.net.socket.getaddrinfo",
                return_value=[(2, 1, 6, "", ("127.0.0.1", 443))],
            ),
            self.assertRaises(ValueError),
        ):
            _validated_public_url("https://careers.example.com/jobs")


class RequestFailureTests(unittest.TestCase):
    def test_broken_public_responses_become_ordinary_failures(self) -> None:
        for error in (IncompleteRead(b"partial"), InvalidURL("bad ?token=private")):
            with (
                self.subTest(error=error),
                patch("scripts.net._validated_public_url"),
                patch("scripts.net._OPENER.open", side_effect=error),
                self.assertRaises(OSError) as caught,
            ):
                get_public_html("https://careers.example.com/")
            self.assertNotIn("private", str(caught.exception))

    def test_redirects_containing_spaces_are_followed(self) -> None:
        target = "https://careers.example.com/search?query=Job%20Opportunities&a=%2F"
        redirect = http_error(302, {"Location": "/search?query=Job Opportunities&a=%2F"})
        with (
            patch("scripts.net._validated_public_url"),
            patch(
                "scripts.net._OPENER.open", side_effect=[redirect, response(target, b"ok")]
            ) as opened,
        ):
            self.assertEqual(get_public_html("https://careers.example.com/"), (target, "ok"))
        self.assertEqual(opened.call_args.args[0].full_url, target)

    def test_truncated_api_response_is_retried(self) -> None:
        with (
            patch("scripts.net.time.sleep"),
            patch(
                "scripts.net._OPENER.open",
                side_effect=[IncompleteRead(b"["), response(API, b"[]")],
            ),
        ):
            self.assertEqual(get_json(API), [])

    def test_permanent_errors_and_unbounded_rate_limits_are_not_retried(self) -> None:
        for error in (http_error(404, body=b"gone"), http_error(429)):
            with (
                self.subTest(status=error.code),
                patch("scripts.net.time.sleep") as sleep,
                patch("scripts.net._OPENER.open", side_effect=error) as opened,
                self.assertRaises(RequestError) as caught,
            ):
                get_json(API)
            self.assertEqual(caught.exception.status, error.code)
            self.assertEqual(opened.call_count, 1)
            sleep.assert_not_called()

    def test_short_retry_after_is_honored(self) -> None:
        limited = http_error(429, {"Retry-After": "3"})
        with (
            patch("scripts.net.time.sleep") as sleep,
            patch("scripts.net._OPENER.open", side_effect=[limited, response(API, b"[]")]),
        ):
            self.assertEqual(get_json(API), [])
        sleep.assert_called_once_with(3.0)


if __name__ == "__main__":
    unittest.main()
