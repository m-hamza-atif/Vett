FROM docker:28.5.2-cli AS docker-cli
FROM jenkins/jenkins:2.580.3-lts-jdk21
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-httpx python3-yaml \
    && rm -rf /var/lib/apt/lists/*
COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-cli /usr/local/libexec/docker/cli-plugins/docker-buildx /usr/local/libexec/docker/cli-plugins/docker-buildx
ARG KUBECTL_VERSION=v1.34.3
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    url="https://dl.k8s.io/release/${KUBECTL_VERSION}/bin/linux/${arch}/kubectl"; \
    curl -fsSL "$url" -o /usr/local/bin/kubectl; \
    curl -fsSL "$url.sha256" -o /tmp/kubectl.sha256; \
    echo "$(cat /tmp/kubectl.sha256)  /usr/local/bin/kubectl" | sha256sum --check; \
    chmod 0755 /usr/local/bin/kubectl; \
    rm /tmp/kubectl.sha256
USER jenkins
COPY --chown=jenkins:jenkins jenkins/plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
COPY --chown=jenkins:jenkins jenkins/bootstrap.groovy /usr/share/jenkins/ref/init.groovy.d/vett.groovy
