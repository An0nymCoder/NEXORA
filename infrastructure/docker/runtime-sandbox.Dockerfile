# NEXORA Runtime Sandbox (Hardened non-root image, read-only rootfs friendly)
# Intended to run with: --network=none --read-only --cap-drop=ALL
# --security-opt=no-new-privileges:true --security-opt=seccomp=seccomp-nexora-runtime.json
# Mount /workspace/work as writable volume and /tmp as tmpfs.
FROM debian:bookworm-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/workspace/work \
    TMPDIR=/tmp

RUN apt-get update && \
    apt-get install -y --no-install-recommends ca-certificates python3 && \
    rm -rf /var/lib/apt/lists/* && \
    groupadd --gid 10001 nexora && \
    useradd --uid 10001 --gid 10001 --home-dir /workspace/work --shell /usr/sbin/nologin nexora && \
    mkdir -p /workspace/work && \
    chown -R nexora:nexora /workspace && \
    chmod 0750 /workspace /workspace/work

USER 10001:10001
WORKDIR /workspace/work

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD test -d /workspace/work && test -r /workspace/work
