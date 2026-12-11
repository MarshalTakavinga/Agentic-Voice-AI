# syntax=docker/dockerfile:1.7
FROM python:3.13-slim AS build
WORKDIR /build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.lock pyproject.toml README.md ./
COPY piiguard ./piiguard
RUN pip install --prefix=/install -r requirements.lock && pip install --prefix=/install --no-deps .

FROM python:3.13-slim AS runtime
LABEL org.opencontainers.image.title="voice-pii-guard" \
      org.opencontainers.image.description="PII redaction for contact-center text, transcripts and call audio (portfolio project)" \
      org.opencontainers.image.licenses="MIT"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd --system app && useradd --system --gid app --home /app --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=build /install /usr/local
USER app
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "piiguard.api:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
