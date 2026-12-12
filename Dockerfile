FROM python:3.14-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 IN_CONTAINER=1 OMP_NUM_THREADS=1
RUN useradd --create-home guard && mkdir runtime && chown guard runtime
COPY requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir torch==2.14.1 --index-url https://download.pytorch.org/whl/cpu
COPY app app
COPY migrations migrations
COPY alembic.ini .
COPY benchmarks benchmarks
COPY data data
USER guard
CMD ["sh","-c","python -m alembic upgrade head && python -m app.cli seed && exec python -m uvicorn app.api:create_app --factory --host 0.0.0.0 --port 8000 --no-access-log"]
