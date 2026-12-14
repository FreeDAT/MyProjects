FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY moteur moteur
COPY migrations migrations
COPY alembic.ini exemple.json ./
COPY artefacts artefacts
COPY politiques politiques
RUN useradd --create-home moteur
USER moteur
EXPOSE 8000
# migrations puis API
CMD ["sh", "-c", "alembic upgrade head && uvicorn moteur.api:app --host 0.0.0.0 --port 8000 --workers 2"]
