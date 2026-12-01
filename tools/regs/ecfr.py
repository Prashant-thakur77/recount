"""Parse an eCFR section XML file into paragraphs keyed by their citation path.

eCFR paragraphs use a fixed designation hierarchy:

    level 1  (a), (b), ...      lowercase letters
    level 2  (1), (2), ...      arabic numerals
    level 3  (i), (ii), ...     lowercase roman numerals
    level 4  (A), (B), ...      uppercase letters
    level 5  (1), (2), ...      italic arabic numerals
    level 6  (i), (ii), ...     italic roman numerals

One <P> element can open several levels at once, for example "(d) Heading. (1) Heading—(i) text".
Each designation in that run gets the same paragraph text, so a citation of any of them resolves.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from xml.etree.ElementTree import Element
from xml.etree.ElementTree import ParseError as XmlParseError

from defusedxml import DefusedXmlException, ElementTree

# A designation may be italic outside or inside its parentheses: "<I>(1)</I>" or "(<I>1</I>)".
_MARKER = re.compile(r"\s*(?:<I>)?\((?:<I>)?([a-zA-Z0-9]{1,6})(?:</I>)?\)(?:</I>)?\s*")
_HEADING = re.compile(r"<I>[^<]*</I>\s*(?:[\u2014\u2013-]\s*)?")
_ROMAN = {
    "i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
    "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15, "xvi": 16, "xvii": 17, "xviii": 18,
    "xix": 19, "xx": 20,
}  # fmt: skip


class ParseError(ValueError):
    """The section's paragraph designations could not be placed in the hierarchy."""


@dataclass(frozen=True)
class Paragraph:
    section: str
    path: tuple[str, ...]
    text: str

    @property
    def citation(self) -> str:
        return f"7 CFR {self.section}" + "".join(f"({p})" for p in self.path)


def _leading_markers(inner_xml: str) -> list[str]:
    markers: list[str] = []
    pos = 0
    while True:
        m = _MARKER.match(inner_xml, pos)
        if not m:
            return markers
        markers.append(m.group(1))
        pos = m.end()
        h = _HEADING.match(inner_xml, pos)
        if h:
            pos = h.end()


def _next_letter(c: str) -> str:
    return chr(ord(c) + 1)


def _level_for(marker: str, path: list[tuple[int, str]]) -> int:
    """Pick the hierarchy level of a designation given the current open path."""
    levels = {level: value for level, value in path}
    deepest = path[-1][0] if path else 0

    if marker.isdigit():
        n = int(marker)
        if 5 in levels and n == int(levels[5]) + 1:
            return 5
        if deepest >= 4 and n == 1:
            return 5
        return 2
    if marker.isupper():
        return 4

    roman = _ROMAN.get(marker)
    if roman is not None:
        if 6 in levels and roman == _ROMAN.get(levels[6], -1) + 1:
            return 6
        if roman == 1 and deepest == 5:
            return 6
        if 3 in levels and roman == _ROMAN.get(levels[3], -1) + 1:
            return 3
        letter_next = 1 in levels and marker == _next_letter(levels[1])
        if roman == 1 and deepest >= 2 and not letter_next:
            return 3
    if len(marker) == 1 and (not path or marker == _next_letter(levels.get(1, "`"))):
        return 1
    if roman is not None and roman == 1 and deepest >= 2:
        return 3
    # The first item of a list is sometimes run into its parent's sentence, as in
    # "(1) Earned income shall include: (i) All wages ...", so "(ii)" can open a level
    # whose "(i)" never started a paragraph of its own.
    if roman is not None and deepest == 5 and 6 not in levels:
        return 6
    if roman is not None and deepest in (2, 3, 4) and 3 not in levels:
        return 3
    raise ParseError(f"cannot place designation ({marker}) after {path}")


def _inner_xml(element: Element) -> str:
    parts = [element.text or ""]
    for child in element:
        attrs = "".join(f' {k}="{v}"' for k, v in child.attrib.items())
        inner = _inner_xml(child)
        parts.append(f"<{child.tag}{attrs}>{inner}</{child.tag}>{child.tail or ''}")
    return "".join(parts)


def paragraph_text(element: Element) -> str:
    """The paragraph's text exactly as published, with markup removed."""
    return "".join(element.itertext()).strip()


def parse_section(xml_path: Path) -> tuple[str, str, list[Paragraph]]:
    """Return (section number, section heading, paragraphs) for one eCFR section file."""
    try:
        root = ElementTree.parse(xml_path).getroot()
    except (XmlParseError, DefusedXmlException) as exc:
        raise ParseError(f"{xml_path}: malformed XML: {exc}") from exc
    if root is None:
        raise ParseError(f"{xml_path}: empty document")
    section = root.attrib.get("N", "")
    head = root.find("HEAD")
    heading = paragraph_text(head) if head is not None else ""
    if not section:
        raise ParseError(f"{xml_path}: no section number")

    paragraphs: list[Paragraph] = []
    path: list[tuple[int, str]] = []
    for p in root.iter("P"):
        text = paragraph_text(p)
        markers = _leading_markers(_inner_xml(p))
        if not markers:
            # Continuation text (for example a closing sentence after a list) belongs to the
            # paragraph that is currently open.
            if path:
                paragraphs.append(Paragraph(section, tuple(v for _, v in path), text))
            continue
        for marker in markers:
            level = _level_for(marker, path)
            path = [(lv, v) for lv, v in path if lv < level]
            path.append((level, marker))
            paragraphs.append(Paragraph(section, tuple(v for _, v in path), text))
    return section, heading, paragraphs


def index_paragraphs(paragraphs: list[Paragraph]) -> dict[str, str]:
    """Map each citation to its paragraph text. Continuation text is appended on a new line."""
    index: dict[str, str] = {}
    for paragraph in paragraphs:
        key = paragraph.citation
        if key in index and index[key] != paragraph.text:
            index[key] = index[key] + "\n" + paragraph.text
        else:
            index.setdefault(key, paragraph.text)
    return index
