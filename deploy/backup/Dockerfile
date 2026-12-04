FROM postgres:16-alpine

RUN apk add --no-cache openssl python3
COPY scripts/backup_postgres.py /opt/aegis/backup_postgres.py
COPY deploy/backup/entrypoint.sh /opt/aegis/entrypoint.sh
RUN sed -i 's/\r$//' /opt/aegis/entrypoint.sh

USER postgres
ENTRYPOINT ["/bin/sh", "/opt/aegis/entrypoint.sh"]
