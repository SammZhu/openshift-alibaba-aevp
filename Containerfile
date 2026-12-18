FROM docker.io/library/node:22-bookworm-slim AS node
FROM docker.io/library/postgres:16-bookworm
COPY --from=node /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends git python3-venv ca-certificates \
    && python3 -m venv /opt/venv && apt-get clean
ENV PATH="/opt/venv/bin:/usr/lib/postgresql/16/bin:$PATH" AEVP_PG_BIN=/usr/lib/postgresql/16/bin \
    AEVP_CONTAINER=1 LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/aevp
COPY requirements-ci.txt .
RUN grep -v '^playwright==' requirements-ci.txt > /tmp/runtime.txt && pip install --no-cache-dir -r /tmp/runtime.txt && node -v && ansible-playbook --version
ENV AEVP_PROFILES=/opt/aevp/artifacts/profiles ANSIBLE_LOCAL_TEMP=/tmp/portal-tmp ANSIBLE_REMOTE_TEMP=/tmp/portal-remote HOME=/tmp
COPY ansible.cfg portal.yml metadata.yml ./
COPY backend/ backend/
COPY config/ config/
COPY fixtures/ fixtures/
COPY gitops/ gitops/
COPY operator/ operator/
COPY persistence/ persistence/
COPY src/ src/
RUN mkdir -p artifacts && chown postgres:postgres artifacts
USER postgres
ENTRYPOINT ["ansible-playbook","-i","localhost,","portal.yml"]
