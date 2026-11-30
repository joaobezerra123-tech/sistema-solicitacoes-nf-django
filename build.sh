#!/usr/bin/env bash
# Executado pelo Render a cada deploy
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py makemigrations --check --dry-run || echo "AVISO: models.py e migrations divergem"
python manage.py migrate --no-input
python manage.py popular_demo          # só grava se o banco estiver vazio
