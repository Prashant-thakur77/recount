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


def test_repeated_designation_keeps_both_texts(tmp_path: Path) -> None:
    path = tmp_path / "273.97.xml"
    path.write_text(
        '<DIV8 N="273.97"><HEAD>x</HEAD><P>(e) Head. (1) One.</P><P>(2) Two:</P>'
        "<P>(i) First.</P><P>(iv) Fourth.</P><P>(iv) Repeated fourth.</P><P>(3) Three.</P></DIV8>",
        encoding="utf-8",
    )
    index = index_paragraphs(parse_section(path)[2])
    assert index["7 CFR 273.97(e)(2)(iv)"] == "(iv) Fourth.\n(iv) Repeated fourth."
    assert index["7 CFR 273.97(e)(3)"] == "(3) Three."


def test_items_run_together_in_one_paragraph(tmp_path: Path) -> None:
    path = tmp_path / "273.96.xml"
    path.write_text(
        '<DIV8 N="273.96"><HEAD>x</HEAD><P>(e) <I>Head.</I> (20) Accounts:</P>'
        "<P>(i) First; (ii) second; and</P><P>(iii) Third.</P><P>(f) Next.</P></DIV8>",
        encoding="utf-8",
    )
    index = index_paragraphs(parse_section(path)[2])
    assert index["7 CFR 273.96(e)(20)(iii)"] == "(iii) Third."
    assert index["7 CFR 273.96(f)"] == "(f) Next."


def test_roman_i_after_letter_h_is_told_apart_by_heading(tmp_path: Path) -> None:
    path = tmp_path / "273.95.xml"
    path.write_text(
        '<DIV8 N="273.95"><HEAD>x</HEAD><P>(h) <I>Transfers.</I> (1) Asked.</P>'
        "<P>(2) Not affected:</P><P>(i) Excluded items;</P><P>(ii) Fair sales.</P>"
        "<P>(i) <I>Non-household members.</I> (1) Handled.</P></DIV8>",
        encoding="utf-8",
    )
    index = index_paragraphs(parse_section(path)[2])
    assert index["7 CFR 273.95(h)(2)(i)"] == "(i) Excluded items;"
    assert index["7 CFR 273.95(h)(2)(ii)"] == "(ii) Fair sales."
    assert index["7 CFR 273.95(i)(1)"].startswith("(i) Non-household members.")


def test_inline_first_item_is_citable(tmp_path: Path) -> None:
    path = tmp_path / "273.94.xml"
    path.write_text(
        '<DIV8 N="273.94"><HEAD>x</HEAD><P>(b) <I>Income.</I> Defined.</P>'
        "<P>(1) Earned income shall include: (i) All wages.</P><P>(ii) Self-employment.</P>"
        "</DIV8>",
        encoding="utf-8",
    )
    index = index_paragraphs(parse_section(path)[2])
    assert index["7 CFR 273.94(b)(1)(i)"] == "(1) Earned income shall include: (i) All wages."
    assert index["7 CFR 273.94(b)(1)(ii)"] == "(ii) Self-employment."


def test_real_wage_paragraph_is_citable() -> None:
    root = Path(__file__).resolve().parents[2]
    index = index_paragraphs(parse_section(root / "regs" / "ecfr" / "273.9.xml")[2])
    assert "(i) All wages and salaries of an employee" in index["7 CFR 273.9(b)(1)(i)"]
