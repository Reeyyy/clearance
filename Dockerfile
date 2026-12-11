# Build the frontend, then serve it from the API in a single image.

FROM node:26-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/ ./
RUN uv sync --locked --no-dev
COPY company/ /app/company/
COPY --from=web /web/dist /app/web
ENV PATH="/app/backend/.venv/bin:$PATH" \
    CLEARANCE_COMPANY_DIR=/app/company \
    CLEARANCE_STATIC_DIR=/app/web
USER nobody
EXPOSE 8000
# Each start resets the demo to the same company, people and documents.
CMD ["sh", "-c", "clearance seed && uvicorn --factory clearance.api:create_app --host 0.0.0.0 --port 8000"]
