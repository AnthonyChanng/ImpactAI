FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.lock
# The API imports backend and ml. ml is needed to load the model bundle, which holds its classes.
COPY backend ./backend
COPY ml ./ml
# The model version a hosted API serves: the files it reads, without the predictions, which are
# in the database (deploy/model/README.md). Set ARTIFACT_DIR=/app/deploy/model to use it.
# Docker Compose mounts ml/artifacts and points ARTIFACT_DIR there instead.
COPY deploy/model ./deploy/model
RUN pip install --no-deps --no-cache-dir -e .
EXPOSE 8000
# A host such as Render sets PORT. Without it the API listens on 8000.
CMD ["sh", "-c", "exec uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
