FROM python:3.12-alpine
WORKDIR /app
COPY serveur serveur
COPY web web
USER nobody
CMD ["python", "-m", "serveur"]
