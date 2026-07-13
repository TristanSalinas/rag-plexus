# Python ETL image, shared by the `crawler` and `processor` services (they only
# differ by command). Includes Playwright Chromium for the crawler. Runs as a
# non-root user. No node_modules — fully separate from the Astro web tier.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /app

# Install Python dependencies (and the etl package) first for layer caching.
COPY pyproject.toml ./
COPY etl ./etl
RUN pip install .

# Playwright Chromium + its system libraries (needs root). Only the crawler uses
# the browser, but both services share this image.
RUN python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/*

# Non-root user with access to the app and the browser cache.
RUN useradd --create-home --uid 1000 appuser \
    && chown -R appuser:appuser /app /ms-playwright
USER appuser

# Default command; the crawler service overrides this with `python -m etl.crawl`.
CMD ["python", "-m", "etl.process"]
