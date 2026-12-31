# One image for the API and the three MCP servers. docker-compose.yml chooses what each one runs.
FROM ghcr.io/astral-sh/uv:0.13.15 AS uv

FROM python:3.12-slim-trixie
COPY --from=uv /uv /bin/
ENV UV_NO_DEV=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

# The libraries change less than the code, so they get a layer of their own.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project

COPY . .
RUN uv sync --locked
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1

# The data is synthetic and always the same, so it can live in the image.
RUN python -m scripts.generate_data

# The program can only write to runs/, not to its own code.
RUN useradd --create-home app && mkdir runs && chown app runs
USER app
