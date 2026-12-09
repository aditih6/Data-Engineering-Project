cd Data-Engineering-Project
nano docker/crawler/DockerfileFROM python:3.12-slim
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && playwright install --with-deps chromium
ENV PYTHONPATH=/app/crawler:/app \
    PYTHONUNBUFFERED=1
WORKDIR /app
