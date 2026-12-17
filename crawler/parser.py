"""Parse an abadis word page into structured sections."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup

from crawler.logger import setup_logger

log = setup_logger("parser")

# Fallback chains for the page shell: a single renamed class must not make the
# whole page unparseable (MED-08).
_MAIN_SELECTORS = ("div.boxMain", "main", "div#boxWrd")
_WORD_BOX_SELECTORS = ("div#boxWrd", "#boxWrd")
_CONTENT_SELECTORS = ("article", "div.boxBd", "div.boxBdNop")

# Arabic -> Persian character normalization
_NORM_MAP = str.maketrans({
    "\u064A": "\u06CC",  # ي -> ی
    "\u0643": "\u06A9",  # ك -> ک
})
_WS_RE = re.compile(r"[ \t\u00A0]+")


def normalize_canonical(s: str) -> str:
    """Normalize a word string for canonical matching."""
    if not s:
        return ""
    s = s.strip()
    s = s.translate(_NORM_MAP)
    s = _WS_RE.sub(" ", s)
    return s


@dataclass
class ParsedSection:
    source_key: str
    source_title: str
    content_text: str


@dataclass
class ParsedWord:
    display_form: str
    canonical: str
    pronunciation: Optional[str]
    english_mean: Optional[str]
    sections: list[ParsedSection] = field(default_factory=list)


class WordParser:
    def __init__(self, source_mapping_path: Path):
        with open(source_mapping_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        self._mapping: dict[str, str] = data.get("mappings", {})
        self._excluded: set[str] = set(data.get("excluded_titles", []))

    def _map_source(self, title: str) -> Optional[str]:
        if title in self._excluded:
            return None
        if title in self._mapping:
            return self._mapping[title]
        # Unknown title: use a stable, derived key so we never lose data.
        # Future abadis additions will show up as custom_<title> instead
        # of being silently dropped.
        key = normalize_canonical(title).replace(" ", "_")
        return f"custom_{key}"

    @staticmethod
    def _first_match(tag, selectors: tuple[str, ...]):
        for selector in selectors:
            el = tag.select_one(selector)
            if el is not None:
                return el
        return None

    def parse(
        self,
        html: str,
        skip_unknown_sources: bool = True,
    ) -> Optional[ParsedWord]:
        soup = BeautifulSoup(html, "lxml")

        box_main = self._first_match(soup, _MAIN_SELECTORS)
        if not box_main:
            return None
        box_wrd = self._first_match(box_main, _WORD_BOX_SELECTORS) or box_main
        h1 = box_wrd.find("h1") or box_main.find("h1")
        if not h1:
            return None
        display_form = h1.get_text(strip=True)
        if not display_form:
            return None
        canonical = normalize_canonical(display_form)

        pronunciation: Optional[str] = None
        pron_el = box_wrd.find("div", class_="boxLtr") or box_main.find(
            "div", class_="boxLtr"
        )
        if pron_el:
            txt = pron_el.get_text(strip=True).strip("/").strip()
            if txt:
                pronunciation = txt

        english_mean: Optional[str] = None
        eng_box = box_main.find("div", class_="boxEnMean") or soup.find(
            "div", class_="boxEnMean"
        )
        if eng_box:
            # <l> is a non-standard tag; fall back to the box text if it is
            # renamed (MED-08).
            l_el = eng_box.find("l")
            txt = (l_el or eng_box).get_text(strip=True)
            if txt:
                english_mean = txt

        sections: list[ParsedSection] = []
        luns = soup.find_all("div", class_="lun") or soup.find_all(
            attrs={"t": True}
        )
        for lun in luns:
            # `t` is a non-standard attribute; accept data-t and, as a last
            # resort, the visible section heading (MED-08).
            title = lun.get("t") or lun.get("data-t")
            if not title:
                heading = lun.select_one("div.boxHd h2, h2")
                if heading:
                    title = heading.get_text(strip=True)
            if not title:
                continue
            source_key = self._map_source(title)
            if source_key is None:
                if skip_unknown_sources:
                    continue
                source_key = "unknown_" + normalize_canonical(title)

            content_el = self._first_match(lun, _CONTENT_SELECTORS)
            content_text = content_el.get_text("\n", strip=True) if content_el else ""
            if not content_text:
                # A titled section that looks like a dictionary entry but
                # yields nothing is a selector-drift signal (MED-08).
                if lun.select_one("div.boxHd, h2"):
                    log.warning(
                        f"No extractable content for section {title!r}; "
                        "selectors may have drifted"
                    )
                continue

            sections.append(
                ParsedSection(
                    source_key=source_key,
                    source_title=title,
                    content_text=content_text,
                )
            )

        return ParsedWord(
            display_form=display_form,
            canonical=canonical,
            pronunciation=pronunciation,
            english_mean=english_mean,
            sections=sections,
        )
