FROM node:22-bookworm-slim AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM postgres:16-bookworm AS postgres-tools

FROM python:3.12-slim-bookworm AS ai-su-app

ARG APP_BUILD_SHA=unversioned
ARG APP_BUILD_ID=local

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    APP_ENV=production \
    AI_SU_DATA_ROOT=/var/lib/ai-su \
    FORECAST_STORE_ROOT=/var/lib/ai-su/forecast \
    AI_SU_WEATHER_PACKAGE_DIR=/app/output/weather-all-kazakhstan-20261123 \
    APP_BUILD_SHA=${APP_BUILD_SHA} \
    APP_BUILD_ID=${APP_BUILD_ID}

RUN groupadd --gid 10001 ai-su \
    && useradd --uid 10001 --gid ai-su --create-home --shell /usr/sbin/nologin ai-su

RUN apt-get update \
    && apt-get install --no-install-recommends -y libexpat1 libgomp1 postgresql-client \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-all.txt ./
COPY backend/requirements.txt backend/requirements.txt
COPY AI-For-Energy-parser/requirements.txt AI-For-Energy-parser/requirements.txt
COPY AI-For-Energy-parser/requirements-dwh.txt AI-For-Energy-parser/requirements-dwh.txt
COPY AI-For-Energy-parser/requirements-graph.txt AI-For-Energy-parser/requirements-graph.txt
COPY AI-For-Energy-parser/requirements-forecast.txt AI-For-Energy-parser/requirements-forecast.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --index-url https://download.pytorch.org/whl/cpu torch \
    && pip install -r requirements-all.txt

COPY --from=postgres-tools /usr/lib/postgresql/16/bin/pg_restore /usr/local/bin/pg_restore
ENV KZ_REFERENCE_HYDROGRAPHY_ROOT=/snapshot/runtime/AI-For-Energy-parser/storage/bronze/derived/hydro_kazakhstan
ENV KZ_BASIN_BOUNDARIES_PATH=/snapshot/gis/basin_boundaries.geojson
ENV KZ_ADMIN_BOUNDARIES_PATH=/snapshot/gis/administrative_boundaries.geojson

COPY backend/ /app/backend/
COPY scripts/ /app/scripts/
COPY AI-For-Energy-parser/ /app/AI-For-Energy-parser/
COPY --from=frontend-builder /build/frontend/dist/ /app/frontend/dist/
COPY scripts/container-entrypoint.sh /usr/local/bin/ai-su-entrypoint

RUN chmod 0555 /usr/local/bin/ai-su-entrypoint \
    && mkdir -p /var/lib/ai-su/artifacts /var/lib/ai-su/forecast /var/lib/ai-su/parser /var/cache/ai-su \
    && mkdir -p /var/lib/ai-su/eo /var/lib/ai-su/derived_gis /app/backend/data/processed \
    && mkdir -p /app/data/assessment_context /app/output/basin-coverage /app/output/hydropower-potential /app/output/dwh-marts /app/output/weather-all-kazakhstan-20261123 \
    && ln -s /var/lib/ai-su/eo /app/backend/data/processed/eo \
    && ln -s /var/lib/ai-su/derived_gis /app/data/derived_gis \
    && rm -rf /app/AI-For-Energy-parser/storage \
    && ln -s /var/lib/ai-su/parser /app/AI-For-Energy-parser/storage \
    && chown -R ai-su:ai-su /var/lib/ai-su /var/cache/ai-su /app/output/hydropower-potential

USER ai-su
EXPOSE 8000
VOLUME ["/var/lib/ai-su", "/var/cache/ai-su"]
HEALTHCHECK --interval=20s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

ENTRYPOINT ["/usr/local/bin/ai-su-entrypoint"]
CMD ["serve"]
