FROM python:3.12-slim

WORKDIR /opt/pipeline
COPY requirements-pipeline.txt .
RUN pip install --no-cache-dir -r requirements-pipeline.txt
COPY pipeline/ pipeline/
COPY dbt/ dbt/

ENV ENTREPOT=/opt/pipeline/data/entrepot.duckdb
# Par défaut : extraction de la veille, chargement, puis modèles et tests dbt
CMD ["sh", "-c", "python -m pipeline.extract --debut $(date -d yesterday +%F) --fin $(date -d yesterday +%F) && python -m pipeline.load && cd dbt && dbt build --profiles-dir ."]
