FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1 \
    SOVEREIGN_STUDIO_HOST=0.0.0.0 \
    SOVEREIGN_STUDIO_PORT=8770

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

EXPOSE 8770
CMD ["python", "server.py"]
