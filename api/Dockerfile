# The API image for Railway (the "api" service, and the "notify" cron job runs it too).
# Build from the repo root, because it also needs ml/grocery_detector/data.yaml:
#   docker build -f api/Dockerfile -t pantry-api .
#
# No torch, so the receipt reader is off here and scans return the sample receipt (see README,
# "Deploying to Railway"). Migrations run before each deploy (the service's pre-deploy command), not at start.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app/api

# Dependencies first, so a code-only change doesn't reinstall them. Editable, so the code keeps
# finding api/data/ and ../ml/ next to it.
COPY api/pyproject.toml ./
COPY api/app ./app
RUN pip install -e .

COPY api/ ./
COPY ml/grocery_detector/data.yaml /app/ml/grocery_detector/data.yaml

EXPOSE 8000
# An empty host listens on every interface, IPv4 and IPv6: Railway's health check uses IPv4 and
# its private network (the web service's /api proxy) uses IPv6. "::" alone would be IPv6-only,
# because Python's asyncio sets IPV6_V6ONLY on it.
CMD ["sh", "-c", "exec uvicorn app.main:app --host '' --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips '*'"]
