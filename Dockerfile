FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt requirements-cloudrun.txt ./
RUN pip install --no-cache-dir -r requirements-cloudrun.txt
COPY . .

# O Cloud Run informa a porta pela variável PORT (normalmente 8080).
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 app:app
