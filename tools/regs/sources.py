"""Where the saved regulation text comes from. Shared by the fetcher and the registry builder."""

from __future__ import annotations

SECTIONS = ("273.9", "273.10", "273.17")
API = "https://www.ecfr.gov/api/versioner/v1/full/{date}/title-7.xml?part=273&section={section}"
# Point-in-time reader link, so the page a reader opens shows the same text that was saved.
READER = "https://www.ecfr.gov/on/{date}/title-7/section-{section}"
