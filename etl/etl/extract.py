"""Boilerplate-stripping extraction with trafilatura.

Turns a raw crawled page (HTML) into clean main content as Markdown (headers
preserved so the chunker can be header-aware), plus a title.

The target site wraps pages in a nav/header/footer shell and a `tarteaucitron`
cookie-consent widget. trafilatura's precision mode drops real content on
template-heavy pages (falling back to the cookie banner), while recall mode
leaks the nav menu. So we pre-clean the DOM (remove chrome + consent widget)
and then extract with recall mode.
"""
from __future__ import annotations

import html as _html
import logging
import re

import trafilatura
from lxml import html as lxml_html

logging.getLogger("trafilatura").setLevel(logging.ERROR)

# Tags that are structurally chrome, never main content. Includes this site's
# Angular chrome components (content lives in app-ckeditor-content,
# app-publication-detail, app-member-info, app-address-list, app-professionnal-detail…).
_DROP_TAGS = [
    "script", "style", "noscript", "nav", "header", "footer", "aside",
    # Angular chrome components (NOT app-page-*-switch — those wrap the content).
    "app-header", "app-footer", "app-social-media", "app-back-button",
]

# id/class substrings (case-insensitive) that mark chrome / consent widgets.
_DROP_NEEDLES = [
    "tarteaucitron", "cookie", "consent",
    "navbar", "breadcrumb", "offcanvas", "menu", "sidebar",
]

_COOKIE_MARKER = "En autorisant ces services tiers"


def _ci_contains(attr: str, needle: str) -> str:
    return f"//*[contains(translate(@{attr},'{needle.upper()}','{needle}'),'{needle}')]"


def _preclean(raw_html: str) -> str:
    """Remove nav/header/footer/aside and cookie-consent nodes before extraction."""
    try:
        doc = lxml_html.fromstring(raw_html)
    except Exception:
        return raw_html

    xpaths = [f"//{tag}" for tag in _DROP_TAGS]
    for needle in _DROP_NEEDLES:
        xpaths.append(_ci_contains("id", needle))
        xpaths.append(_ci_contains("class", needle))

    for xp in xpaths:
        for el in doc.xpath(xp):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)

    return lxml_html.tostring(doc, encoding="unicode")


def _fallback_title(raw_html: str) -> str:
    m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.I | re.S)
    if not m:
        return ""
    return _html.unescape(re.sub(r"\s+", " ", m.group(1)).strip())


def extract_content(raw_html: str, url: str) -> dict | None:
    """Return {'content': markdown, 'title': str} or None if nothing usable."""
    cleaned = _preclean(raw_html)
    markdown = trafilatura.extract(
        cleaned,
        url=url,
        output_format="markdown",
        include_comments=False,
        include_tables=True,
        favor_recall=True,        # after pre-clean, capture the full main content
    )
    if not markdown:
        return None
    markdown = markdown.strip()
    # Guard: if the consent banner still leaked through, treat as no content.
    if not markdown or _COOKIE_MARKER in markdown:
        return None

    title = ""
    try:
        meta = trafilatura.extract_metadata(raw_html)
        if meta and meta.title:
            title = meta.title.strip()
    except Exception:
        pass
    if not title:
        title = _fallback_title(raw_html)

    return {"content": markdown, "title": title}
