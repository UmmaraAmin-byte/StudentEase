FROM python:3.13-slim
RUN pip install --no-cache-dir uv
WORKDIR /srv
# The app's user cannot write here, so without compiled files every start would compile everything again.
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY features features
COPY service service
COPY models models
RUN python -m compileall -q features service
RUN useradd --system app
USER app
EXPOSE 8100
# Only the backend can reach this port.
CMD ["uvicorn", "service.app:app", "--host", "0.0.0.0", "--port", "8100"]
