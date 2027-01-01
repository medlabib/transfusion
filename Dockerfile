# Pin ubuntu:24.04@sha256:... for strict base-image reproducibility.
FROM ubuntu:24.04 AS builder

ARG BLOOD_VERSION=0.0.30
ARG BLOOD_SHA256=634709a5df3dcea0b6922ad6d48c426cfe92987f1457c4a13e678ab4915cf1ab

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates clang curl git lld \
    && rm -rf /var/lib/apt/lists/*

RUN curl --fail --silent --show-error --location \
        "https://github.com/anomalyco/blood/releases/download/v${BLOOD_VERSION}/blood-${BLOOD_VERSION}-linux-x86_64.tar.gz" \
        -o /tmp/blood.tar.gz \
    && echo "${BLOOD_SHA256}  /tmp/blood.tar.gz" | sha256sum -c - \
    && mkdir -p /opt/blood \
    && tar -xzf /tmp/blood.tar.gz -C /opt/blood \
    && rm /tmp/blood.tar.gz

ENV PATH="/opt/blood:${PATH}"
WORKDIR /src
COPY . .

RUN mkdir -p /out \
    && blood pkg fetch \
    && blood build --release --frozen -o /out/transfusion

FROM ubuntu:24.04 AS runtime

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --system transfusion \
    && useradd --system --gid transfusion --home-dir /data --no-create-home transfusion \
    && mkdir -p /data \
    && chown transfusion:transfusion /data \
    && chmod 0700 /data

COPY --from=builder /out/transfusion /usr/local/bin/transfusion

ENV TRANSFUSION_HOST=0.0.0.0 \
    TRANSFUSION_PORT=8000

USER transfusion
WORKDIR /data
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["sh", "-c", "curl -fsS http://127.0.0.1:${TRANSFUSION_PORT:-8000}/health >/dev/null"]

# Terminate TLS at Caddy, nginx, or a load balancer; Blood's pkg/tls is unaudited.
ENTRYPOINT ["/usr/local/bin/transfusion"]
CMD ["serve", "--db", "/data/transfusion.db"]
