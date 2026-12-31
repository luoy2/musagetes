# The service in one process. The same image runs at home (compose.yaml) and hosted: `setup` makes the tables, `serve` is the service.
FROM python:3.12-slim-trixie AS packages
COPY server/requirements.lock /
RUN python -m venv --without-pip /app/.venv && pip --python /app/.venv/bin/python install --no-cache-dir --only-binary :all: -r /requirements.lock

FROM python:3.12-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg postgresql-client-17 rsync && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home musagetes && install -d -o musagetes -g musagetes -m 700 /state /backup
COPY --from=packages /app/.venv /app/.venv
COPY . /app
RUN mv /app/deploy/config.docker.json /app/ && ln -s /app/musagetes /usr/local/bin/musagetes
# inside a container 127.0.0.1 is reached by nobody; who may come in from outside is decided where the port is published
# PYTHONPATH: the commands that docs/self-hosting.md gives, and that people have kept, load the program from /app
ENV MUSAGETES_ADDRESS=0.0.0.0 MUSAGETES_PORT=58470 MUSAGETES_STATE=/state MUSAGETES_CONFIG=/app/config.docker.json PYTHONPATH=/app/server
USER 10001
VOLUME /state
EXPOSE 58470
HEALTHCHECK --start-period=30s CMD ["/app/.venv/bin/python", "-c", "import os, urllib.request as u; u.urlopen('http://127.0.0.1:' + os.environ['MUSAGETES_PORT'] + '/health', timeout=5)"]
ENTRYPOINT ["musagetes"]
CMD ["serve"]
