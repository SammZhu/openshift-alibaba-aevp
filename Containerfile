# Shared, multi-architecture Red Hat UBI 10 manifest. No foreign OS layers.
FROM registry.access.redhat.com/ubi10/ubi@sha256:9eb2c13b59afb3323196fce465fdb9a5c36234f6de3cf3c687798f16fe995184
LABEL name="aevp/standalone" \
      vendor="SammZhu" \
      maintainer="SammZhu" \
      version="0.0.0-dev" \
      release="2" \
      summary="AEVP standalone assessment and validation portal" \
      description="Local engineering lab with read-only cluster checks, PostgreSQL metadata and a fixed Ansible task queue." \
      org.opencontainers.image.source="https://github.com/SammZhu/openshift-alibaba-aevp" \
      org.opencontainers.image.base.name="registry.access.redhat.com/ubi10/ubi" \
      org.opencontainers.image.base.digest="sha256:9eb2c13b59afb3323196fce465fdb9a5c36234f6de3cf3c687798f16fe995184"
RUN dnf -y --disablerepo='*' --enablerepo='ubi-10-*-baseos-rpms' --enablerepo='ubi-10-*-appstream-rpms' --setopt=install_weak_deps=False \
      install nodejs git-core python3 python3-pip shadow-utils zlib findutils postgresql \
    && dnf clean all && python3.12 -m venv /opt/venv \
    && groupadd -g 1001 aevp && useradd -u 1001 -g 1001 -M -d /tmp -s /sbin/nologin aevp
RUN mkdir -p /licenses && ln -s /usr/share/licenses /licenses/rpm
ENV PATH="/opt/venv/bin:$PATH" AEVP_PG_BIN=/usr/bin PGHOST=/tmp/aevp-db PGUSER=aevp PGDATABASE=postgres \
    AEVP_CONTAINER=1 LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/aevp
COPY requirements-ci.txt .
RUN grep -v '^playwright==' requirements-ci.txt > /tmp/runtime.txt \
    && pip install --no-cache-dir --only-binary=:all: -r /tmp/runtime.txt && pip check \
    && node -v && ansible-playbook --version && psql --version && pg_dump --version \
    && cd /opt/venv/lib/python3.12/site-packages \
    && find . -type f \( -path '*.dist-info/licenses/*' -o -iname 'license*' -o -iname 'copying*' -o -iname 'notice*' \) -exec cp --parents -t /licenses {} +
ENV AEVP_PROFILES=/opt/aevp/artifacts/profiles ANSIBLE_LOCAL_TEMP=/tmp/portal-tmp ANSIBLE_REMOTE_TEMP=/tmp/portal-remote HOME=/tmp
COPY ansible.cfg portal.yml metadata.yml ./
COPY releases.yml ./
COPY backend/ backend/
COPY executor/aap.py executor/aap.py
COPY config/ config/
COPY fixtures/ fixtures/
COPY gitops/ gitops/
COPY operator/ operator/
COPY persistence/ persistence/
COPY src/ src/
RUN mkdir -p artifacts && chown 1001:1001 artifacts
ARG AEVP_REVISION=development
ENV AEVP_REVISION=$AEVP_REVISION
USER 1001:1001
ENTRYPOINT ["ansible-playbook","-i","localhost,","portal.yml"]
