# Messenger bridge for browser-use + Gemini.
# Build from the repo root:
#   docker build -f messenger_agent/Dockerfile -t browser-use-messenger .
# Run with the environment variables documented in messenger_agent/README.md.
FROM python:3.11-slim
WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir -e . \
    && pip install --no-cache-dir -r messenger_agent/requirements.txt \
    && playwright install chromium --with-deps
ENV PORT=8080
EXPOSE 8080
CMD ["sh", "-c", "uvicorn messenger_agent.app:app --host 0.0.0.0 --port ${PORT:-8080}"]
