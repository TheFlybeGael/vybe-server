FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY vybe_server.py .

ENV HOST=0.0.0.0
EXPOSE 8000

CMD ["python", "vybe_server.py"]
