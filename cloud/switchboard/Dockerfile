# Cloud switchboard server image: the fleetkit/ package only, standard library only, no secret built in.
# Build context is the repository root: docker build -f cloud/switchboard/Dockerfile .  (owner-gated: see README.md)
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
RUN useradd -m -u 10001 -s /usr/sbin/nologin switchboard \
 && mkdir -p /data && chown switchboard:switchboard /data
WORKDIR /app
COPY fleetkit/ /app/fleetkit/
ENV PYTHONPATH=/app
USER 10001
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python3", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["python3", "-m", "fleetkit.switchboard.remote_server", "--host", "0.0.0.0", "--port", "8080", "--db", "/data/state.db"]
