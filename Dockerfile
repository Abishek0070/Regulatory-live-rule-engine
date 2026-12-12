FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY agents/__init__.py agents/__init__.py
COPY agents/RIA_agent agents/RIA_agent
COPY workflow_events.py .
COPY gateway/__init__.py gateway/llm_settings.py gateway/
FROM base AS api
USER 65532:65532
CMD ["uvicorn","agents.RIA_agent.service:app","--host","0.0.0.0","--port","8000","--limit-concurrency","8","--no-access-log"]
FROM base AS parser
ENV LITEPARSE_MODEL_DIR=/opt/liteparse/models
RUN lit models pull ocria-nano && chmod -R a+rX /opt/liteparse
RUN mkdir /ipc && chown 65532:65532 /ipc
USER 65532:65532
CMD ["sh","-c","rm -f /ipc/parser.sock && exec uvicorn agents.RIA_agent.document_parser:app --uds /ipc/parser.sock --limit-concurrency 3"]
