# Worker image: Ubuntu 22.04 plus what Vitis 2024.2 needs from the system. Vitis itself is mounted, never copied.
# Base image by digest, packages by version (packages.txt) from a dated Ubuntu snapshot: the same image on any host.
FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f AS certs
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates

FROM ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f
ARG SNAPSHOT=20261215T000000Z
# the snapshot archive is https only, and the base image has no certificates
COPY --from=certs /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
COPY packages.txt /etc/vitis-worker-packages.txt
# localedef: Vitis aborts at start without the locale en_US.UTF-8
RUN set -e; for s in jammy jammy-updates jammy-security; do \
      echo "deb https://snapshot.ubuntu.com/ubuntu/$SNAPSHOT $s main universe"; done > /etc/apt/sources.list; \
    apt-get update; \
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $(cat /etc/vitis-worker-packages.txt); \
    localedef -i en_US -f UTF-8 en_US.UTF-8; \
    dpkg-query -W -f '${Package}=${Version}\n' | sort > /tmp/have; \
    sort /etc/vitis-worker-packages.txt | comm -23 - /tmp/have > /tmp/missing; \
    if [ -s /tmp/missing ]; then echo "not installed as pinned:"; cat /tmp/missing; exit 1; fi; \
    rm -rf /tmp/have /tmp/missing /var/lib/apt/lists/* /var/cache/apt/*
ENV PYTHONDONTWRITEBYTECODE=1
