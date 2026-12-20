# The app: sniffs pages for streams with its own headless Firefox, and relays them.
#   docker build -t mextract .

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    # Firefox goes here instead of root's home, so the app user can run it.
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /srv
# Playwright's bundled Node driver needs libatomic, which slim images lack.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
# --with-deps: also the system libraries Firefox needs.
RUN pip install --no-cache-dir -r requirements.txt \
 && playwright install --with-deps firefox \
 && rm -rf /var/lib/apt/lists/*
COPY mextract mextract
RUN useradd --create-home app
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz')"
CMD ["uvicorn", "mextract.app:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
