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
RUN python -m pip install --no-cache-dir --only-binary=:all: -r /tmp/requirements.txt

COPY phase2/common.py phase2/policy.json phase2/
COPY phase2d/calendar_features.py phase2d/
COPY phase3a/access.py phase3a/sources.py phase3a/
COPY phase4/baselines.py phase4/design.py phase4/evaluate.py phase4/
COPY phase5/models.py phase5/
COPY phase6a/api.py phase6a/artifacts.py phase6a/contracts.py phase6a/demo.py phase6a/inference.py phase6a/inputs.py phase6a/synthetic_fixture.json phase6a/

ENV PHASE6A_PROFILE=synthetic
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=4s --start-period=15s --retries=6 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/health/ready', timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "phase6a.api:app", "--host", "0.0.0.0", "--port", "8000"]
