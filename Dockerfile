FROM python:3.12-alpine
WORKDIR /app
COPY serveur serveur
COPY web web
RUN mkdir /donnees && chown nobody /donnees
ENV DONNEES=/donnees
VOLUME /donnees
USER nobody
CMD ["python", "-m", "serveur"]
