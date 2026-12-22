FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir flask==3.1.3 waitress==3.0.2 dnspython==2.9.2
RUN useradd --uid 1000 --create-home app && install -d -o app -g app /data
COPY app /app
USER app
WORKDIR /app
VOLUME /data
EXPOSE 8080
CMD ["python", "app.py"]
HEALTHCHECK --interval=1m --timeout=5s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8080/', timeout=4)"]
