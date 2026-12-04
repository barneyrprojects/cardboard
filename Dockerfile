FROM python:3.15.2-alpine

WORKDIR /usr/src/cardboard

# install psycopg2 dependencies
RUN apk update && apk add \
    build-base \
    gcc \
    libffi-dev \
    musl-dev \
    postgresql-dev \
    python3-dev \
    tzdata \
    procps

# install npm & yarn
RUN apk add --update nodejs yarn

RUN pip install --upgrade pip
# Install Poetry in its own virtualenv so `poetry install` (which installs into
# the system Python below) can't up/downgrade Poetry's own dependencies mid-run.
RUN python -m venv /opt/poetry && /opt/poetry/bin/pip install poetry \
    && ln -s /opt/poetry/bin/poetry /usr/local/bin/poetry
RUN poetry config virtualenvs.create false
COPY pyproject.toml poetry.lock ./
RUN poetry install

# Install npm dependencies
COPY ./package.json ./yarn.lock ./
RUN yarn install
