FROM python:3.11-slim
WORKDIR /app
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv
COPY pyproject.toml ./
COPY src ./src
RUN uv --no-cache pip install --system .
COPY configs ./configs
COPY registry ./registry
ENV RADAR_PROJECT_ROOT=/app
EXPOSE 8000
CMD ["uvicorn", "radar.serving.api:app", "--host", "0.0.0.0", "--port", "8000"]
