ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
RUN apt-get update && apt-get install --yes --no-install-recommends ca-certificates patch \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/verigym
COPY pyproject.toml README.md ./
COPY contracts contracts
COPY cli cli
COPY evaluator evaluator
COPY orchestrator orchestrator
COPY qc_engine qc_engine
COPY tasks tasks
RUN pip install --no-cache-dir .
COPY infra/docker/fixture_setup.py infra/docker/read_evidence.py /opt/verigym/
USER 65532:65532
ENV PYTHONDONTWRITEBYTECODE=1 TZ=UTC LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONHASHSEED=0 HOME=/workspace
