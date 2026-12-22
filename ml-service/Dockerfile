FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app:/app/ml-service
WORKDIR /app
COPY ml-service/requirements.txt ml-service/requirements.txt
RUN pip install --no-cache-dir -r ml-service/requirements.txt
ARG INCLUDE_ENGINE=false
COPY ml-service/engine.txt ml-service/engine.txt
RUN if [ "$INCLUDE_ENGINE" = "true" ]; then apt-get update && apt-get install -y --no-install-recommends libgomp1 && pip install --no-cache-dir -r ml-service/engine.txt -r ml-service/requirements.txt; fi
COPY src ./src
COPY ml-service/app ./ml-service/app
RUN useradd --create-home --uid 10001 cinematch
USER cinematch
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1","--no-access-log"]
