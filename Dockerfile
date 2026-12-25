# lego (certificats Let's Encrypt) : image officielle de ses auteurs. Celle de Debian n'a pas tous les fournisseurs DNS
FROM goacme/lego:v4.35.2@sha256:ae124a405844759b201b31efbd7a0ba302dbd16e86f2fb177c4b6db8bdc782c8 AS lego

FROM python:3.13-slim-trixie
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client openssl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=lego /lego /usr/local/bin/lego
# Versions figees, dependances comprises : pip refuse tout paquet dont l'empreinte differe
COPY requirements.txt /
RUN pip install --no-cache-dir --require-hashes --only-binary :all: -r /requirements.txt
RUN useradd --uid 1000 --create-home app && install -d -o app -g app /data
COPY app /app
COPY server /server
USER app
WORKDIR /app
VOLUME /data
EXPOSE 8080 8443
CMD ["python", "app.py"]
HEALTHCHECK --interval=1m --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/', timeout=4)"]
