FROM python:3.13.3-slim-bookworm@sha256:56a11364ffe0fee3bd60af6d6d5209eba8a99c2c16dc4c7c5861dc06261503cc

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2
WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
COPY deploy/api.lock /tmp/requirements.txt
RUN --mount=type=secret,id=ca --mount=type=bind,target=/src \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi \
    && python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt \
    && cd /src && cp --parents \
        phase10/artifacts.py \
        phase2/common.py \
        phase2/policy.json \
        phase2d/calendar_features.py \
        phase3a/access.py \
        phase3a/features.py \
        phase3a/sources.py \
        phase3b/build.py \
        phase3b/features.py \
        phase4/baselines.py \
        phase4/design.py \
        phase4/evaluate.py \
        phase5/models.py \
        phase5b/scoring.py \
        phase6a/api.py \
        phase6a/artifacts.py \
        phase6a/contracts.py \
        phase6a/demo.py \
        phase6a/final.py \
        phase6a/inference.py \
        phase6a/inputs.py \
        phase6a/synthetic_fixture.json \
        phase7/config.py \
        phase7/data.py \
        phase8/PROTOCOL.md \
        phase8/evaluate.py \
        phase8/freeze.sha256 \
        phase8/frozen_models.json \
        phase8/historical_results/freeze.sha256 \
        phase8/historical_results/metrics.csv \
        phase9/config.py \
        phase9/integrity.py \
        reports/meteorology/STATION_GRID_POINTS.json \
        /app/ && chmod -R a+rX /app

ENV PHASE6A_PROFILE=synthetic
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=4s --start-period=15s --retries=6 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health/ready', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "phase6a.api:app", "--host", "0.0.0.0", "--port", "8000"]
