#!/usr/bin/env bash
# HDFS redundancy test, run on node1 (master).
#   bash tests/redundancy_test.sh            (log saved to redundancy_test.log)
#
# 1. writes a test file (replication 3) and records its checksum
# 2. keeps READING (and verifying the checksum) and SAVING files in the background
# 3. you switch off one worker PC's DataNode while that is running
# 4. shows that every read/write still succeeded and HDFS re-replicated the lost blocks
set -uo pipefail
SIZE_MB=${SIZE_MB:-256}       # 2 blocks of 128 MB
DURATION=${DURATION:-300}     # seconds of continuous read/write
LOG=redundancy_test.log
H="docker exec namenode hdfs"
exec > >(tee "$LOG") 2>&1

live() { $H dfsadmin -report -live 2>/dev/null | grep -E "^Live datanodes|^Name:"; }

echo "===== $(date) | BEFORE: DataNodes ====="
live

echo "===== Creating ${SIZE_MB} MB test file in HDFS (replication 3) ====="
docker exec namenode bash -c "head -c ${SIZE_MB}M /dev/urandom > /tmp/test.bin && md5sum /tmp/test.bin | cut -d' ' -f1 > /tmp/test.md5"
EXPECTED=$(docker exec namenode cat /tmp/test.md5)
$H dfs -mkdir -p /redundancy
$H dfs -put -f /tmp/test.bin /redundancy/base.bin
$H fsck /redundancy/base.bin -files -blocks -locations | grep -E "blk_|Average block replication"

end=$((SECONDS + DURATION))
reader() {
  i=0
  while [ $SECONDS -lt $end ]; do
    i=$((i+1))
    got=$(docker exec namenode bash -c "hdfs dfs -cat /redundancy/base.bin 2>/dev/null | md5sum | cut -d' ' -f1")
    [ "$got" = "$EXPECTED" ] && echo "$(date +%T) READ  #$i OK" || echo "$(date +%T) READ  #$i FAIL ($got)"
  done
}
writer() {
  i=0
  while [ $SECONDS -lt $end ]; do
    i=$((i+1))
    $H dfs -put -f /tmp/test.bin /redundancy/write_$((i % 2)).bin 2>/dev/null \
      && echo "$(date +%T) WRITE #$i OK" || echo "$(date +%T) WRITE #$i FAIL"
  done
}
reader & R=$!
writer & W=$!

echo
echo ">>> Reading and writing for ${DURATION}s. NOW switch off one worker, e.g. on node3 run:"
echo ">>>     docker compose stop datanode nodemanager"
echo

wait $R $W

echo "===== $(date) | AFTER: DataNodes (the stopped one is 'dead' after ~90 s) ====="
live
echo "===== Block health of the test files ====="
$H fsck /redundancy -files -blocks -locations | grep -E "Under-replicated|Missing|Corrupt|Status|Average block replication"

ok=$(grep -cE "(READ|WRITE) +#[0-9]+ OK" "$LOG"); fail=$(grep -cE "(READ|WRITE) +#[0-9]+ FAIL" "$LOG")
echo
echo "===== RESULT: $ok operations OK, $fail failed ====="
[ "$fail" -eq 0 ] && echo "PASS: HDFS kept serving reads and writes with one worker down." \
                  || echo "Some operations failed; check the timestamps against when the worker was stopped."
echo "Restart the worker afterwards:  docker compose start datanode nodemanager"
