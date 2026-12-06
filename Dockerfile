# syntax=docker/dockerfile:1
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Force refreshing Debian security packages during CI builds
ARG APT_CACHE_BUST=0

RUN echo "Security refresh: ${APT_CACHE_BUST}" >/dev/null \
    && apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
        openssl libssl3t64 openssl-provider-legacy \
    && for pkg in openssl libssl3t64 openssl-provider-legacy; do \
         version="$(dpkg-query -W -f='${Version}' "$pkg")"; \
         echo "$pkg=$version"; \
         dpkg --compare-versions "$version" ge "3.5.10-1~deb13u1"; \
       done \
    && rm -rf /var/lib/apt/lists/*
    
# 1) Dependencies first: this layer is cached until requirements.txt changes
COPY requirements.txt .
RUN pip install -r requirements.txt

# 2) Code and training data
COPY src/ src/
COPY train_model.py churn_v1.csv ./

# 3) Bake the model into the image so /health works on startup.
#    model.py expects /app/artifacts/model.joblib
RUN mkdir -p artifacts && python train_model.py --no-mlflow

# 4) Run as non-root
RUN useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health', timeout=2)"

CMD ["uvicorn", "src.app.main:app", "--host", "0.0.0.0", "--port", "8000"]