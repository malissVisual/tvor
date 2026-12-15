FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY tvor_server.py .
ENV TVOR_DB=/data/tvor.db TVOR_WEBY=/data/weby
VOLUME /data
EXPOSE 8080
CMD ["uvicorn", "tvor_server:app", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers"]
