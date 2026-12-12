FROM python:3.12-slim
WORKDIR /gateway
ENV PYTHONDONTWRITEBYTECODE=1 \
    LITELLM_MODE=PRODUCTION
COPY gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY gateway/litellm_config.yaml .
USER 65532:65532
EXPOSE 4000
# Refuse to start without a master key: the proxy would otherwise accept unauthenticated calls.
CMD ["sh","-c","test -n \"$LITELLM_MASTER_KEY\" || { echo 'LITELLM_MASTER_KEY is required' >&2; exit 1; }; exec litellm --config /gateway/litellm_config.yaml --host 0.0.0.0 --port 4000"]
