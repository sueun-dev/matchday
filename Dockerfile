# MatchDay — container image for the hosted project URL (e.g. Google Cloud Run).
#
# Demo mode is zero-dependency and always works (great for a judge-facing URL).
# For the live Gemini + MongoDB MCP path, uncomment the pip install and set
# MATCHDAY_MODE=live + GOOGLE_API_KEY + MDB_MCP_CONNECTION_STRING (see docs/DEPLOY.md).
FROM python:3.11-slim

WORKDIR /app
COPY . /app

# --- live mode only (needs Node.js for the MongoDB MCP server) ---
# RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm \
#  && pip install --no-cache-dir -e '.[live]' \
#  && rm -rf /var/lib/apt/lists/*

ENV MATCHDAY_MODE=offline
# Cloud Run provides $PORT (defaults to 8080); the server honours it.
ENV PORT=8080
EXPOSE 8080

CMD ["python", "-m", "matchday.cli", "serve"]
