# Hadoop 3.4.3 on Java 11. Works on Intel (amd64) and Apple Silicon / ARM (arm64) VMs.
# (The official apache/hadoop images are amd64-only, so we build our own.)
FROM eclipse-temurin:11-jre

ARG HADOOP_VERSION=3.4.3
ARG TARGETARCH
ENV HADOOP_HOME=/opt/hadoop
ENV PATH=$PATH:/opt/hadoop/bin:/opt/hadoop/sbin \
    HADOOP_CONF_DIR=/opt/hadoop/etc/hadoop

RUN apt-get update && apt-get install -y --no-install-recommends curl procps \
 && rm -rf /var/lib/apt/lists/* \
 && SUFFIX=$([ "$TARGETARCH" = "arm64" ] && echo "-aarch64" || echo "") \
 && F=hadoop-${HADOOP_VERSION}${SUFFIX}.tar.gz \
 && ( curl -fSL https://dlcdn.apache.org/hadoop/common/hadoop-${HADOOP_VERSION}/$F -o /tmp/h.tgz \
   || curl -fSL https://archive.apache.org/dist/hadoop/common/hadoop-${HADOOP_VERSION}/$F -o /tmp/h.tgz ) \
 && mkdir -p $HADOOP_HOME /hadoop/dfs \
 && tar xzf /tmp/h.tgz -C $HADOOP_HOME --strip-components=1 \
 && rm -rf /tmp/h.tgz $HADOOP_HOME/share/doc

COPY conf/ $HADOOP_CONF_DIR/
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
