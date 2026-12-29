FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FINANCEBOT_MODE=demo

RUN apt-get update \
    && apt-get install -y --no-install-recommends libcairo2 fonts-dejavu-core tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --require-hashes -r requirements.txt
COPY financebot/ ./financebot/
USER 10001:10001
ENTRYPOINT ["python", "-m", "financebot"]
CMD ["demo"]
