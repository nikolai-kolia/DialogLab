FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORTAL_HOME=/srv/dialoglab
WORKDIR /app/research/annotation
COPY portal/requirements.txt /tmp/requirements.txt
RUN --mount=type=secret,id=pip_ca \
    if [ -s /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; \
    pip install --no-cache-dir --disable-pip-version-check --requirement /tmp/requirements.txt \
    && groupadd --gid 10001 dialoglab \
    && useradd --uid 10001 --gid dialoglab --no-create-home --shell /usr/sbin/nologin dialoglab \
    && install -d -o dialoglab -g dialoglab -m 0700 /srv/dialoglab /srv/transfer
COPY --chown=10001:10001 prepare_review.py merge_reviews.py rubric.md ./
COPY --chown=10001:10001 portal/*.py ./portal/
COPY --chown=10001:10001 portal/static/ ./portal/static/
USER 10001:10001
EXPOSE 8780
CMD ["gunicorn", "--bind", "0.0.0.0:8780", "--no-control-socket", "--worker-class", "gthread", "--workers", "1", "--threads", "4", "--timeout", "60", "--worker-tmp-dir", "/tmp", "--umask", "0077", "portal.app:create_app()"]
