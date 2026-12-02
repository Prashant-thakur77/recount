# One image: the web UI built with Node, served with the API by uvicorn.

FROM node:20-slim AS web
WORKDIR /src/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
# AWS Lambda Web Adapter: lets this same HTTP server run on Lambda. Inert anywhere else.
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1
WORKDIR /app

# Dependencies first, for layer caching.
COPY pyproject.toml uv.lock ./
COPY engine/pyproject.toml engine/hatch_build.py engine/
COPY engine/recount_engine engine/recount_engine
COPY engine/params engine/params
COPY regs/registry.yaml regs/registry.yaml
RUN uv sync --frozen --no-dev

COPY api api
COPY data/golden data/golden
COPY evidence/runs evidence/runs
COPY evals/results evals/results
COPY evals/baseline.json evals/NEGATIVE_RESULTS.md evals/
COPY --from=web /src/web/dist web/dist

RUN useradd --create-home --uid 10001 recount && chown -R recount /app
USER recount
ENV PORT=8080 AWS_LWA_READINESS_CHECK_PATH=/api/health
EXPOSE 8080
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn api.main:app --host 0.0.0.0 --port ${PORT}"]
