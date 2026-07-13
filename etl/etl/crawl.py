"""crawler service entrypoint (Phase 1).

Crawls SITE_URL (read from the environment, never hardcoded) and saves raw pages
to data/raw/. Strategy:

  1. Read robots.txt; honour it for our user agent and read any declared sitemaps.
  2. Sitemap-first: if a sitemap yields in-domain URLs, crawl those (authoritative)
     and do NOT follow links. Otherwise fall back to BFS link-following from the
     start URL up to CRAWL_MAX_DEPTH.
  3. Stay on the start URL's host, dedupe normalised URLs, cap at CRAWL_MAX_PAGES.
  4. Render each page with Playwright (handles JS) and persist {url, crawledAt,
     status, content_type, html} as one JSON file per page.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import time
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urldefrag, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from playwright.sync_api import Response, sync_playwright

from .config import Settings, load_settings

USER_AGENT = "Mozilla/5.0 (compatible; rag-plexus-crawler/0.1)"

# Extensions we never try to render as HTML pages.
_ASSET_EXT = {
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".svg", ".ico", ".css",
    ".js", ".json", ".xml", ".zip", ".gz", ".tar", ".rar", ".7z", ".mp3",
    ".mp4", ".avi", ".mov", ".webm", ".woff", ".woff2", ".ttf", ".eot",
    ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".rss",
}

_DEFAULT_DELAY_S = 0.5          # politeness delay between requests
_NAV_TIMEOUT_MS = 30_000
_RENDER_SETTLE_MS = 1_200       # let client-side JS paint after load
_SITEMAP_MAX = 50               # safety cap on nested sitemap fetches


# --------------------------------------------------------------------------- #
# URL helpers
# --------------------------------------------------------------------------- #
def normalize_url(url: str) -> str | None:
    """Return a canonical http(s) URL (fragment stripped, no trailing slash),
    or None if the URL is not http(s)."""
    url, _ = urldefrag(url.strip())
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return None
    netloc = parsed.netloc.lower()
    # Drop default ports.
    if netloc.endswith(":80"):
        netloc = netloc[:-3]
    elif netloc.endswith(":443"):
        netloc = netloc[:-4]
    path = parsed.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    rebuilt = f"{parsed.scheme}://{netloc}{path}"
    if parsed.query:
        rebuilt += f"?{parsed.query}"
    return rebuilt


def host_of(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def is_probably_html(url: str) -> bool:
    path = urlparse(url).path.lower()
    ext = os.path.splitext(path)[1]
    return ext not in _ASSET_EXT


# --------------------------------------------------------------------------- #
# robots.txt + sitemaps
# --------------------------------------------------------------------------- #
def load_robots(client: httpx.Client, start_url: str) -> tuple[RobotFileParser, list[str]]:
    """Fetch robots.txt with our UA. Returns (parser, declared sitemap urls).
    A missing/unreadable robots.txt means allow-all."""
    parsed = urlparse(start_url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    try:
        resp = client.get(robots_url)
        if resp.status_code == 200:
            rp.parse(resp.text.splitlines())
        else:
            rp.allow_all = True
    except Exception as exc:  # network error -> be permissive but log
        print(f"[crawler] robots.txt unreadable ({exc}); assuming allow-all")
        rp.allow_all = True
    sitemaps = list(rp.site_maps() or [])
    return rp, sitemaps


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def collect_sitemap_urls(client: httpx.Client, sitemap_urls: list[str], base_host: str) -> list[str]:
    """Recursively resolve sitemap(s)/sitemap-indexes into a list of page URLs
    on base_host."""
    found: list[str] = []
    seen_sitemaps: set[str] = set()
    queue = deque(sitemap_urls)
    while queue and len(seen_sitemaps) < _SITEMAP_MAX:
        sm_url = queue.popleft()
        if sm_url in seen_sitemaps:
            continue
        seen_sitemaps.add(sm_url)
        try:
            resp = client.get(sm_url)
            if resp.status_code != 200:
                continue
            raw = resp.content
            if sm_url.endswith(".gz") or resp.headers.get("content-type", "").endswith("gzip"):
                raw = gzip.decompress(raw)
            root = ET.fromstring(raw)
        except Exception as exc:
            print(f"[crawler] sitemap {sm_url} skipped ({exc})")
            continue

        tag = _strip_ns(root.tag)
        locs = [el.text.strip() for el in root.iter() if _strip_ns(el.tag) == "loc" and el.text]
        if tag == "sitemapindex":
            queue.extend(locs)                       # nested sitemaps
        else:                                        # urlset
            for loc in locs:
                norm = normalize_url(loc)
                if norm and host_of(norm) == base_host and is_probably_html(norm):
                    found.append(norm)
    # dedupe, preserve order
    return list(dict.fromkeys(found))


# --------------------------------------------------------------------------- #
# persistence
# --------------------------------------------------------------------------- #
def _raw_filename(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".json"


def prune_raw(raw_dir: str, kept_urls: set[str]) -> int:
    """Delete raw files whose URL was NOT crawled this run (pages removed from
    the site). Only safe after an uncapped crawl covering the full set."""
    keep = {_raw_filename(u) for u in kept_urls}
    removed = 0
    for path in glob_json(raw_dir):
        if os.path.basename(path) not in keep:
            os.remove(path)
            removed += 1
    return removed


def glob_json(raw_dir: str) -> list[str]:
    import glob
    return glob.glob(os.path.join(raw_dir, "*.json"))


def save_page(raw_dir: str, url: str, status: int, content_type: str, html: str) -> str:
    name = _raw_filename(url)
    path = os.path.join(raw_dir, name)
    record = {
        "url": url,
        "crawledAt": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "content_type": content_type,
        "html": html,
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(record, fh, ensure_ascii=False)
    return path


# --------------------------------------------------------------------------- #
# crawl
# --------------------------------------------------------------------------- #
@dataclass
class CrawlStats:
    sitemap_used: bool = False
    discovered: int = 0
    saved: int = 0
    skipped_robots: int = 0
    skipped_non_html: int = 0
    errors: int = 0
    saved_urls: list[str] = field(default_factory=list)


def crawl(settings: Settings) -> CrawlStats:
    start = normalize_url(settings.site_url)
    if not start:
        raise SystemExit(f"[crawler] SITE_URL is not a valid http(s) URL: {settings.site_url!r}")
    base_host = host_of(start)
    os.makedirs(settings.raw_dir, exist_ok=True)

    stats = CrawlStats()

    with httpx.Client(
        follow_redirects=True,
        headers={"User-Agent": USER_AGENT},
        timeout=20.0,
    ) as client:
        rp, declared_sitemaps = load_robots(client, start)
        delay = max(_DEFAULT_DELAY_S, rp.crawl_delay(USER_AGENT) or 0)

        # Sitemap-first: declared sitemaps, else the conventional /sitemap.xml.
        candidate_sitemaps = declared_sitemaps or [f"{urlparse(start).scheme}://{urlparse(start).netloc}/sitemap.xml"]
        sitemap_urls = collect_sitemap_urls(client, candidate_sitemaps, base_host)

    # crawl_max_pages <= 0 means "no cap" — crawl all in-domain pages.
    page_limit: float = settings.crawl_max_pages if settings.crawl_max_pages > 0 else float("inf")
    limit_str = str(settings.crawl_max_pages) if settings.crawl_max_pages > 0 else "all"

    follow_links = not sitemap_urls
    if sitemap_urls:
        stats.sitemap_used = True
        frontier = sitemap_urls if page_limit == float("inf") else sitemap_urls[: settings.crawl_max_pages]
        print(f"[crawler] sitemap: {len(sitemap_urls)} in-domain URLs found; "
              f"crawling {len(frontier)} (limit={limit_str})")
    else:
        frontier = [start]
        print(f"[crawler] no usable sitemap; link-following from {start} "
              f"(max_depth={settings.crawl_max_depth}, limit={limit_str})")

    queue: deque[tuple[str, int]] = deque((url, 0) for url in frontier)
    seen: set[str] = set(frontier)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context = browser.new_context(user_agent=USER_AGENT)
        page = context.new_page()
        page.set_default_navigation_timeout(_NAV_TIMEOUT_MS)

        try:
            while queue and stats.saved < page_limit:
                url, depth = queue.popleft()
                stats.discovered += 1

                if not rp.can_fetch(USER_AGENT, url):
                    stats.skipped_robots += 1
                    continue

                try:
                    resp: Response | None = page.goto(url, wait_until="load")
                    status = resp.status if resp else 0
                    ctype = (resp.headers.get("content-type", "") if resp else "").lower()
                    if status >= 400 or "html" not in ctype:
                        stats.skipped_non_html += 1
                        continue
                    page.wait_for_timeout(_RENDER_SETTLE_MS)
                    html = page.content()
                except Exception as exc:
                    stats.errors += 1
                    print(f"[crawler] error {url}: {type(exc).__name__}: {str(exc)[:120]}")
                    continue

                save_page(settings.raw_dir, url, status, ctype, html)
                stats.saved += 1
                stats.saved_urls.append(url)
                print(f"[crawler] [{stats.saved}/{limit_str}] {url}")

                if follow_links and depth < settings.crawl_max_depth:
                    try:
                        hrefs = page.eval_on_selector_all(
                            "a[href]", "els => els.map(e => e.href)"
                        )
                    except Exception:
                        hrefs = []
                    for href in hrefs:
                        norm = normalize_url(href)
                        if (
                            norm
                            and norm not in seen
                            and host_of(norm) == base_host
                            and is_probably_html(norm)
                        ):
                            seen.add(norm)
                            queue.append((norm, depth + 1))

                time.sleep(delay)
        finally:
            context.close()
            browser.close()

    return stats


def main() -> None:
    parser = argparse.ArgumentParser(prog="etl.crawl")
    parser.add_argument(
        "--prune",
        action="store_true",
        help="delete raw files for pages not seen this run (removed pages)",
    )
    args = parser.parse_args()

    settings = load_settings(require_site=True)
    print(f"[crawler] target site : {settings.site_url}")
    print(f"[crawler] limits      : max_depth={settings.crawl_max_depth} "
          f"max_pages={settings.crawl_max_pages}")
    print(f"[crawler] output dir  : {settings.raw_dir}")

    t0 = time.time()
    stats = crawl(settings)
    elapsed = time.time() - t0

    pruned = 0
    if args.prune:
        if stats.saved > 0:
            pruned = prune_raw(settings.raw_dir, set(stats.saved_urls))
        else:
            print("[crawler] --prune skipped: 0 pages saved this run (crawl may have failed)")

    print("\n[crawler] ===== summary =====")
    print(f"[crawler] strategy       : {'sitemap' if stats.sitemap_used else 'link-following'}")
    print(f"[crawler] pages saved    : {stats.saved}  -> {settings.raw_dir}")
    print(f"[crawler] urls visited   : {stats.discovered}")
    print(f"[crawler] skipped robots : {stats.skipped_robots}")
    print(f"[crawler] skipped non-html/4xx : {stats.skipped_non_html}")
    print(f"[crawler] errors         : {stats.errors}")
    if args.prune:
        print(f"[crawler] pruned (removed pages) : {pruned}")
    print(f"[crawler] elapsed        : {elapsed:.1f}s")


if __name__ == "__main__":
    main()
