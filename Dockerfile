FROM python:3.12-slim
WORKDIR /app
COPY service/requirements.txt /app/service/requirements.txt
RUN pip install --no-cache-dir -r service/requirements.txt && useradd -r -u 10001 robinet && mkdir /data && chown robinet /data
COPY service /app/service
COPY local/agent.py /app/local/agent.py
COPY web /app/web
USER robinet
ENV ROBINET_DB=/data/robinet.sqlite3 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
CMD ["waitress-serve","--listen=0.0.0.0:8080","--call","service.app:create_app"]
