FROM python:3.13.3-slim-bookworm@sha256:56a11364ffe0fee3bd60af6d6d5209eba8a99c2c16dc4c7c5861dc06261503cc

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    PHASE6B_API_URL=http://api:8000 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_FILE_WATCHER_TYPE=none \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_THEME_BASE=light \
    STREAMLIT_THEME_PRIMARY_COLOR="#6246d9" \
    STREAMLIT_THEME_BACKGROUND_COLOR="#f4f7fc" \
    STREAMLIT_THEME_SECONDARY_BACKGROUND_COLOR="#ffffff" \
    STREAMLIT_THEME_TEXT_COLOR="#17233c"
WORKDIR /app

COPY deploy/dashboard.lock /tmp/requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt

COPY phase3a/stations.json phase3a/
COPY phase4/results/development_metrics.csv phase4/results/
COPY phase5/results/development_metrics.csv phase5/results/
COPY phase5b/results/development_metrics.csv phase5b/results/
COPY phase6b/app.py phase6b/charts.py phase6b/client.py phase6b/dashboard.css phase6b/delhi_boundary.geojson phase6b/evaluation.py phase6b/

USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=5s --timeout=5s --start-period=15s --retries=6 \
    CMD ["python", "-c", "import os; from urllib.request import urlopen; urlopen('http://127.0.0.1:8501/_stcore/health', timeout=2).close(); urlopen(os.environ['PHASE6B_API_URL'].rstrip('/') + '/health/ready', timeout=2).close()"]
CMD ["python", "-m", "streamlit", "run", "phase6b/app.py", "--server.address", "0.0.0.0", "--server.port", "8501"]
