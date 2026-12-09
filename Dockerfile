FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 COTTON_DB=/data/cotton.db

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY server/ ./server/
COPY run.py ./run.py
COPY scripts/ ./scripts/

VOLUME /data
EXPOSE 8300
CMD ["python", "run.py"]
