"""The eCFR paragraph parser places designations at the right level."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.regs.ecfr import ParseError, index_paragraphs, parse_section

SAMPLE = """<?xml version="1.0" encoding="UTF-8"?>
<DIV8 N="273.99" TYPE="SECTION">
<HEAD>§ 273.99 Sample section.</HEAD>
<P>(a) <I>First.</I> (1) Opening text: (i) inline first item.</P>
<P>(ii) Second item.</P>
<P>(2) <I>Heading</I>—(i) Item under two.</P>
<P>(ii)(A) Option list:</P>
<P>(<I>1</I>) Italic inside.</P>
<P><I>(2)</I> Italic outside.</P>
<P>(B) Next capital.</P>
<P>(b) <I>Second letter.</I> Body.</P>
<P>Continuation sentence for (b).</P>
</DIV8>
"""


@pytest.fixture
def sample(tmp_path: Path) -> dict[str, str]:
    path = tmp_path / "273.99.xml"
    path.write_text(SAMPLE, encoding="utf-8")
    section, heading, paragraphs = parse_section(path)
    assert section == "273.99"
    assert heading == "§ 273.99 Sample section."
    return index_paragraphs(paragraphs)


def test_run_of_designations_shares_text(sample: dict[str, str]) -> None:
    assert sample["7 CFR 273.99(a)"] == sample["7 CFR 273.99(a)(1)"]
    assert sample["7 CFR 273.99(a)(1)"].startswith("(a) First. (1) Opening text")


def test_inline_first_item_lets_second_item_open_level_three(sample: dict[str, str]) -> None:
    assert sample["7 CFR 273.99(a)(1)(ii)"] == "(ii) Second item."


def test_heading_between_designations(sample: dict[str, str]) -> None:
    assert sample["7 CFR 273.99(a)(2)(i)"] == "(2) Heading—(i) Item under two."


@pytest.mark.parametrize(
    ("citation", "text"),
    [
        ("7 CFR 273.99(a)(2)(ii)(A)(1)", "(1) Italic inside."),
        ("7 CFR 273.99(a)(2)(ii)(A)(2)", "(2) Italic outside."),
        ("7 CFR 273.99(a)(2)(ii)(B)", "(B) Next capital."),
    ],
)
def test_italic_level_five(sample: dict[str, str], citation: str, text: str) -> None:
    assert sample[citation] == text


def test_continuation_text_joins_open_paragraph(sample: dict[str, str]) -> None:
    assert sample["7 CFR 273.99(b)"] == ("(b) Second letter. Body.\nContinuation sentence for (b).")


def test_unplaceable_designation_raises(tmp_path: Path) -> None:
    path = tmp_path / "bad.xml"
    path.write_text(
        '<DIV8 N="273.98"><HEAD>x</HEAD><P>(a) One.</P><P>(q) Jump.</P></DIV8>', encoding="utf-8"
    )
    with pytest.raises(ParseError):
        parse_section(path)


def test_malformed_xml_raises_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.xml"
    path.write_text("<DIV8 N='273.1'><P>(a) unclosed", encoding="utf-8")
    with pytest.raises(ParseError, match="malformed XML"):
        parse_section(path)
