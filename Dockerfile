# Satu image untuk web, odds, decision, dan news (perintahnya dibedakan di docker-compose.yml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY pyproject.toml config.yaml ./
COPY src ./src
COPY data/sample ./data/sample
RUN pip install --no-cache-dir --no-deps -e . \
    && useradd --uid 1000 --create-home app \
    && mkdir -p data reports logs \
    && chown -R app:app data reports logs

USER app
EXPOSE 8000
CMD ["uvicorn", "edge_sim.web.app:app", "--host", "0.0.0.0", "--port", "8000"]
