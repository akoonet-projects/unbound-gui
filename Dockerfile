FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*
# Versions figees, dependances comprises : pip refuse tout paquet dont l'empreinte differe
COPY requirements.txt /
RUN pip install --no-cache-dir --require-hashes --only-binary :all: -r /requirements.txt
RUN useradd --uid 1000 --create-home app && install -d -o app -g app /data
COPY app /app
COPY server /server
USER app
WORKDIR /app
VOLUME /data
EXPOSE 8080
CMD ["python", "app.py"]
HEALTHCHECK --interval=1m --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/', timeout=4)"]
