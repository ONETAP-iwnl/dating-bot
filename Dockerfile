FROM python:3.12-slim

# PYTHONPATH нужен команде `arq`: в отличие от `python -m`, она не добавляет текущую папку
# в путь поиска модулей и находила бы пустую заглушку app из site-packages
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/srv

WORKDIR /srv

# Сначала зависимости: слой кэшируется, пока не меняется pyproject.toml
COPY pyproject.toml ./
RUN mkdir app && touch app/__init__.py \
    && pip install . \
    && rm -rf app

COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
COPY scripts ./scripts

RUN useradd --system --uid 10001 bot \
    && mkdir -p /data/photos \
    && chown -R bot:bot /data
USER bot

CMD ["python", "-m", "app.bot.main"]
