FROM python:3.13.3-slim-bookworm@sha256:56a11364ffe0fee3bd60af6d6d5209eba8a99c2c16dc4c7c5861dc06261503cc
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/* && mkdir data && chown 10001:10001 data
COPY phase14a/linux.lock /tmp/linux.lock
RUN --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi \
    && python -m pip install --only-binary=:all: --no-cache-dir -r /tmp/linux.lock && python -m pip check
# Explicit allowlist in job.Dockerfile.dockerignore. No raw data or fitted models.
COPY . /app/
USER 10001:10001
RUN python -m phase14a.job --smoke
ENTRYPOINT ["python", "-m", "phase14a.job"]
