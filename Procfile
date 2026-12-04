release: python manage.py migrate --noinput
web: gunicorn cardboard.asgi:application -k uvicorn_worker.UvicornWorker --log-file -
worker: celery -A cardboard worker -l INFO --without-heartbeat --without-gossip --without-mingle --beat
worker-no-beat: celery -A cardboard worker -l INFO --without-heartbeat --without-gossip --without-mingle
bot: python manage.py rundiscordbot
