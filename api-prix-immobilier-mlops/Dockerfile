# Image de service : uniquement l'API et le modèle entraîné (pas MLflow ni les données)
FROM python:3.12-slim
WORKDIR /srv
# Un seul thread de calcul par processus : sans cela, chaque prédiction lance autant de threads OpenMP que de
# cœurs, et les requêtes simultanées se disputent le processeur (constaté au test de charge)
ENV OMP_NUM_THREADS=1
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt
COPY app/ app/
COPY model/ model/
RUN useradd --create-home api && chown -R api /srv
USER api
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
