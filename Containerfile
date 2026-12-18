# Shared, multi-architecture Red Hat UBI 9 manifest. No foreign OS layers.
FROM registry.access.redhat.com/ubi9/ubi@sha256:35c93b76060e80aa3c44d2581b35e8d8bc1273e49af5fcb26de3ddf0c8d2c61c AS ubi

# UBI 9 does not distribute the PostgreSQL 16 server in its public repos.
FROM ubi AS postgres-build
RUN dnf -y --disablerepo='*' --enablerepo='ubi-9-*' --setopt=install_weak_deps=False \
      install gcc make bzip2 zlib-devel && dnf clean all
WORKDIR /tmp/build
RUN curl --fail --show-error --location --retry 4 --proto '=https' --proto-redir '=https' \
      https://ftp.postgresql.org/pub/source/v16.16/postgresql-16.16.tar.bz2 -o pg.tar.bz2 \
    && echo '9d5cd8633043b75740d5d59749c6b7365e6aeb53c47098b1a5e80bb18f87881a  pg.tar.bz2' | sha256sum -c - \
    && tar -xjf pg.tar.bz2 --strip-components=1 \
    && ./configure --prefix=/opt/pgsql --without-icu --without-readline --disable-rpath CFLAGS='-O2 -fstack-protector-strong' \
    && make -s -j3 && make -s install \
    && install -Dm644 COPYRIGHT /opt/pgsql/LICENSE

FROM ubi
LABEL name="aevp/standalone" \
      vendor="SammZhu" \
      maintainer="SammZhu" \
      version="0.0.0-dev" \
      release="1" \
      summary="AEVP standalone assessment and validation portal" \
      description="Local engineering lab with read-only cluster checks, PostgreSQL metadata and a fixed Ansible task queue." \
      org.opencontainers.image.source="https://github.com/SammZhu/openshift-alibaba-aevp" \
      org.opencontainers.image.base.name="registry.access.redhat.com/ubi9/ubi" \
      org.opencontainers.image.base.digest="sha256:35c93b76060e80aa3c44d2581b35e8d8bc1273e49af5fcb26de3ddf0c8d2c61c"
RUN dnf -y --disablerepo='*' --enablerepo='ubi-9-*' module enable nodejs:22 \
    && dnf -y --disablerepo='*' --enablerepo='ubi-9-*' --setopt=install_weak_deps=False \
      install nodejs git-core python3.12 python3.12-pip shadow-utils zlib findutils \
    && dnf clean all && python3.12 -m venv /opt/venv \
    && groupadd -g 1001 aevp && useradd -u 1001 -g 1001 -M -d /tmp -s /sbin/nologin aevp
COPY --from=postgres-build /opt/pgsql /opt/pgsql
RUN echo /opt/pgsql/lib > /etc/ld.so.conf.d/aevp-pg.conf && ldconfig \
    && install -Dm644 /opt/pgsql/LICENSE /licenses/postgresql/LICENSE \
    && ln -s /usr/share/licenses /licenses/rpm
ENV PATH="/opt/venv/bin:/opt/pgsql/bin:$PATH" AEVP_PG_BIN=/opt/pgsql/bin \
    AEVP_CONTAINER=1 LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1
WORKDIR /opt/aevp
COPY requirements-ci.txt .
RUN grep -v '^playwright==' requirements-ci.txt > /tmp/runtime.txt \
    && pip install --no-cache-dir --only-binary=:all: -r /tmp/runtime.txt && pip check \
    && node -v && ansible-playbook --version && postgres --version && pg_dump --version \
    && cd /opt/venv/lib/python3.12/site-packages \
    && find . -type f \( -path '*.dist-info/licenses/*' -o -iname 'license*' -o -iname 'copying*' -o -iname 'notice*' \) -exec cp --parents -t /licenses {} +
ENV AEVP_PROFILES=/opt/aevp/artifacts/profiles ANSIBLE_LOCAL_TEMP=/tmp/portal-tmp ANSIBLE_REMOTE_TEMP=/tmp/portal-remote HOME=/tmp
COPY ansible.cfg portal.yml metadata.yml ./
COPY backend/ backend/
COPY config/ config/
COPY fixtures/ fixtures/
COPY gitops/ gitops/
COPY operator/ operator/
COPY persistence/ persistence/
COPY src/ src/
RUN mkdir -p artifacts && chown 1001:1001 artifacts
USER 1001:1001
ENTRYPOINT ["ansible-playbook","-i","localhost,","portal.yml"]
