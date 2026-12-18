# Imagem do RetinaIA para o Google Cloud Run (ou qualquer Docker).
# Build:  docker build -t retinaia .
# Rodar:  docker run -p 8080:8080 retinaia   →  http://localhost:8080
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    TF_CPP_MIN_LOG_LEVEL=2

WORKDIR /app

# Dependências primeiro, para o Docker reaproveitar esta camada quando só o código mudar.
# No container usamos tensorflow-cpu: mesma API, imagem bem menor (o Cloud Run não tem GPU aqui).
COPY backend/requirements.txt /tmp/requirements.txt
RUN grep -v '^tensorflow' /tmp/requirements.txt > /tmp/req-cpu.txt \
 && pip install -r /tmp/req-cpu.txt "tensorflow-cpu>=2.20"

# Código, modelos e frontend (o FastAPI serve o frontend como arquivos estáticos)
COPY backend/app backend/app
COPY backend/modelos backend/modelos
COPY backend/run.py backend/run.py
COPY frontend frontend

WORKDIR /app/backend

# O Cloud Run informa a porta em $PORT (8080 por padrão)
ENV HOST=0.0.0.0 PORT=8080
EXPOSE 8080
CMD ["python", "run.py"]
