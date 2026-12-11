FROM python:3.12-slim
# libatomic1 is needed by Playwright's node driver (missing from slim, required on arm64)
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && playwright install --with-deps chromium
ENV PYTHONPATH=/app/crawler:/app \
    PYTHONUNBUFFERED=1
WORKDIR /app
