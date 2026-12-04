ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
WORKDIR /srv/verigym
COPY pyproject.toml README.md alembic.ini ./
COPY cli cli
COPY contracts contracts
COPY evaluator evaluator
COPY orchestrator orchestrator
COPY qc_engine qc_engine
COPY tasks tasks
RUN pip install --no-cache-dir .
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8400
CMD ["uvicorn", "orchestrator.main:app", "--host", "0.0.0.0", "--port", "8400"]
