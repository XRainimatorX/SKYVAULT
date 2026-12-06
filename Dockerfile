# SKYVAULT (Phase 21: one command, `skyvault`; the UI from the same service).
# docker compose up starts the service, a worker, Redis and PostgreSQL.

# The UI: a static Next.js build the service serves at /
FROM node:22-slim AS ui
WORKDIR /ui
COPY ui/package.json ui/package-lock.json ./
RUN npm ci
COPY ui ./
RUN npm run build

FROM python:3.11-slim
WORKDIR /skyvault
COPY pyproject.toml README.md ./
COPY src ./src
COPY data ./data
COPY --from=ui /ui/out ./ui/out
# editable: SKYVAULT reads its own data/ next to src/
# --build-arg EXTRAS=llm adds local model inference for world generation
# (Phase 26: llama.cpp, compiled in the image); weights are mounted at
# SKYVAULT_MODEL_DIR, never baked in
ARG EXTRAS=""
RUN if [ -n "$EXTRAS" ]; then \
        apt-get update && apt-get install -y --no-install-recommends build-essential cmake \
        && pip install --no-cache-dir -e ".[$EXTRAS]" \
        && apt-get purge -y build-essential cmake && rm -rf /var/lib/apt/lists/*; \
    else pip install --no-cache-dir -e .; fi
ENV SKYVAULT_MODEL_DIR=/models

EXPOSE 8000
CMD ["skyvault", "serve", "--host", "0.0.0.0"]
