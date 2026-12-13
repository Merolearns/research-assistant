FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RESEARCH_DB=/data/research.db
WORKDIR /app

COPY requirements.txt .
# gunicorn is the production server; it is not needed for local dev or tests.
RUN pip install --no-cache-dir -r requirements.txt gunicorn==23.0.0

COPY app.py engine.py sources.py store.py ./
COPY data ./data
COPY templates ./templates
COPY static ./static

RUN useradd --create-home app && mkdir -p /data && chown app /data
USER app

EXPOSE 5007
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5007/healthz', timeout=4)"
CMD ["gunicorn", "--bind", "0.0.0.0:5007", "--workers", "2", "--timeout", "30", "app:create_app()"]
