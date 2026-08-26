ARG CLOUDHARNESS_DJANGO

FROM $CLOUDHARNESS_DJANGO

# APP_DIR, PORT and WORKERS come from the base image.
WORKDIR ${APP_DIR}

# nginx fronts the application: it serves the static and uploaded files and
# proxies everything else to uvicorn, both kept alive by supervisord.
RUN apt-get update && apt-get install -y nginx supervisor && apt-get clean

RUN mkdir -p ${APP_DIR}/static/www ${APP_DIR}/persistent

COPY backend/requirements.txt ${APP_DIR}
RUN --mount=type=cache,target=/root/.cache python -m pip install --upgrade pip &&\
    pip3 install --no-cache-dir -r requirements.txt --prefer-binary

COPY backend ${APP_DIR}
RUN python3 -m pip install -e .

RUN python3 manage.py collectstatic --noinput

COPY deploy/resources/nginx.conf /etc/nginx/nginx.conf
COPY deploy/resources/supervisord.properties /etc/supervisor/conf.d/supervisord.properties

EXPOSE 8080

CMD ["supervisord", "-c", "/etc/supervisor/conf.d/supervisord.properties"]
