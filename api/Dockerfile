FROM python:3.15-slim AS production

# uv installs exactly what uv.lock pins (`--frozen`), so an image built today runs the same package
# versions CI tested, not whatever PyPI has newest on the day of the build (`pip install .` ignored
# the lock). uv itself comes from PyPI at a pinned version.
RUN pip install --no-cache-dir uv==0.11.32

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

# build-essential and the xmlsec/libxml headers build python3-saml's xmlsec binding when no wheel
# fits the platform (arm64 images included).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        pkg-config \
        xmlsec1 \
        libxml2-dev \
        libxmlsec1-dev \
        libxslt1-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first (their own layer, rebuilt only when the lock changes), then the app itself.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY app ./app
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
COPY docker-entrypoint.sh ./docker-entrypoint.sh
RUN uv sync --frozen --no-dev --no-cache && chmod +x ./docker-entrypoint.sh

EXPOSE 8010

ENTRYPOINT ["./docker-entrypoint.sh"]

# The release this image is (docker-publish.yml passes the release tag); app_version in config.py.
ARG APP_VERSION=dev
ENV APP_VERSION=$APP_VERSION
