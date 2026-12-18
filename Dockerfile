FROM python:3.13-slim
LABEL org.opencontainers.image.source="https://github.com/2004lkw/FrostScope-LAN"
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FROSTSCOPE_DATA=/data FROSTSCOPE_BIND=0.0.0.0
COPY requirements.txt .
RUN pip install --disable-pip-version-check --no-cache-dir -r requirements.txt \
    && mkdir -p /data && chown 10001:10001 /data
COPY launcher.py Dockerfile ./
COPY frostscope ./frostscope
USER 10001:10001
VOLUME ["/data"]
EXPOSE 8720
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD ["python","-c","from urllib.request import urlopen; urlopen('http://127.0.0.1:8720/api/session', timeout=3).close()"]
CMD ["python", "launcher.py"]
