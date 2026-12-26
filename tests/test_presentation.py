from __future__ import annotations

import unittest
from datetime import date

from scripts.presentation import (
    eligibility_notes,
    job_field,
    short_date,
    short_location,
    short_title,
)


class PresentationTests(unittest.TestCase):
    def test_titles_sort_into_the_expected_field(self) -> None:
        expected = {
            "Software Engineer Graduate (Ads Delivery) - 2027 Start": "software",
            "Data Engineer Co-op": "data-ai",
            "Quantitative Trading Intern": "quant",
            "Embedded Software Engineer Intern": "hardware",
            "AI Product Management Intern": "product",
            "Civil Engineering Intern- Summer 2027": "engineering",
            "Quantitative Pharmacology Intern": "other",
            "Neurology Research Co-op": "other",
        }
        for title, slug in expected.items():
            with self.subTest(title=title):
                self.assertEqual(job_field(title).slug, slug)

    def test_locations_are_shortened(self) -> None:
        expected = {
            "Palo Alto, CA, United States of America": "Palo Alto, CA",
            "Seattle, WA, Austin, TX, Cupertino, CA": "Seattle, WA; Austin, TX +1 more",
            "Dallas, TX; Boise, ID; Brooks, AB, Canada": "Dallas, TX; Boise, ID +1 more",
            "US-MN-BURNSVILLE-NORTH ~ 2900 County Rd 42 W ~ NORTH BLDG": "US-MN-BURNSVILLE-NORTH",
            "Remote in Mali, Remote in Cyprus, Remote in Oman, Remote in USA": (
                "Remote in Mali; Remote in Cyprus +2 more"
            ),
            "Houston, Texas": "Houston, Texas",
            "Santa Clara,CA": "Santa Clara, CA",
            "United States": "United States",
            "": "",
        }
        for value, result in expected.items():
            with self.subTest(value=value):
                self.assertEqual(short_location(value), result)

    def test_titles_drop_scraped_page_suffixes(self) -> None:
        self.assertEqual(short_title("AI Intern Job Details / Ametek, Inc."), "AI Intern")
        self.assertLessEqual(len(short_title("x" * 300)), 110)

    def test_dates_show_the_year_only_when_it_is_not_current(self) -> None:
        today = date(2026, 12, 26)
        self.assertEqual(short_date("2026-12-05", today=today), "Dec&nbsp;5")
        self.assertEqual(short_date("2016-11-11", today=today), "Nov&nbsp;2016")
        self.assertEqual(short_date(None, today=today), "—")

    def test_notes_appear_only_for_known_conditions(self) -> None:
        self.assertEqual(eligibility_notes({"academic_eligibility": {"status": "unavailable"}}), [])
        self.assertEqual(
            eligibility_notes({"sponsorship": "no-sponsorship"}), ["🛂 No visa sponsorship"]
        )
        contradictory = {
            "status": "explicit-window",
            "summary": "2029–2028",
            "requirement_level": "required",
            "graduation_start": "2029",
            "graduation_end": "2028",
        }
        self.assertEqual(eligibility_notes({"academic_eligibility": contradictory}), [])


if __name__ == "__main__":
    unittest.main()
