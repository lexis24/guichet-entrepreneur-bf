# Image de production du Guichet de l'Entrepreneur.
#
# Le corpus documentaire n'est PAS embarqué : il vit dans Neon (PostgreSQL +
# pgvector) et l'application l'interroge par le réseau. L'image ne contient
# donc que le code applicatif et ses dépendances Python.

FROM python:3.11-slim

# PYTHONUNBUFFERED : sans cette variable, les `print()` de l'application
# (« ✅ Connexion Neon + Voyage AI initialisée ») restent dans le tampon de
# Python et n'apparaissent pas dans `docker compose logs` au bon moment.
# PYTHONDONTWRITEBYTECODE : aucun .pyc à conserver dans une image jetable.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dépendances Python.
#
# Copiées AVANT le code applicatif : Docker met cette couche en cache et ne
# réinstalle les paquets que si requirements.txt change. Une modification de
# app.py n'entraîne donc plus de réinstallation complète.
#
# Aucun compilateur n'est nécessaire : psycopg2-BINARY fournit des roues
# précompilées (manylinux) et les autres dépendances sont en Python pur.
# Les paquets gcc et libpq-dev, présents par précaution, alourdissaient
# l'image de plusieurs centaines de mégaoctets sans être utilisés.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Code applicatif. Ce que ce COPY embarque est délimité par .dockerignore :
# ni .env, ni data/, ni .git/.
COPY . .

# Répertoire des pièces jointes du formulaire « Suggérer un document ».
# Créé ici pour que l'image fonctionne même sans volume monté ; en
# production, docker-compose le remplace par un volume afin que les fichiers
# survivent aux reconstructions.
RUN mkdir -p /app/uploads

EXPOSE 8000

CMD ["shiny", "run", "--host", "0.0.0.0", "--port", "8000", "app.py"]
