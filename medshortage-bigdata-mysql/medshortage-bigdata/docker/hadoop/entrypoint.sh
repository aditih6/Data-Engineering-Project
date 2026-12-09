#!/bin/bash
# Start one Hadoop role per container: namenode | datanode | resourcemanager | nodemanager
set -e
: "${NODE_NAME:?set NODE_NAME (node1..node4) in .env}"

case "$1" in
  namenode)
    if [ ! -f /hadoop/dfs/name/current/VERSION ]; then
      echo "Formatting HDFS (first start only)"
      hdfs namenode -format -nonInteractive -clusterId medshortage
    fi
    exec hdfs namenode ;;
  datanode)        exec hdfs datanode ;;
  resourcemanager) exec yarn resourcemanager ;;
  nodemanager)     exec yarn nodemanager ;;
  *)               exec "$@" ;;
esac
