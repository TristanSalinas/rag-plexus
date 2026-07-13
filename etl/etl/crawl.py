"""crawler service entrypoint (Phase 1).

Reads SITE_URL from the environment (never hardcoded), fails fast if missing,
and will crawl sitemap-first with Playwright, staying on-domain, deduping URLs,
respecting robots.txt and the depth/page limits, saving raw HTML to data/raw/.

Skeleton for now — full crawl logic lands in Phase 1.
"""
from __future__ import annotations

from .config import load_settings


def main() -> None:
    settings = load_settings(require_site=True)
    print(f"[crawler] target site : {settings.site_url}")
    print(f"[crawler] limits      : max_depth={settings.crawl_max_depth} "
          f"max_pages={settings.crawl_max_pages}")
    print(f"[crawler] output dir  : {settings.raw_dir}")
    print("[crawler] scaffold OK — Phase 1 implements the Playwright crawl.")


if __name__ == "__main__":
    main()
