FROM python:3.12-slim
WORKDIR /stand
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY scenarios scenarios
ENV PORT=8000 STAND_HOST=0.0.0.0
EXPOSE 8000
# По желанию (INFRA): добавьте HEALTHCHECK, который опрашивает /health.
CMD ["python", "-m", "app.main"]
