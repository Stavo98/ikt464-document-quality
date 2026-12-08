#!/usr/bin/env bash
# Throwaway: run a command and kill it before it can take the whole container down.
# Usage: hypothesis_test/memguard.sh [limit_gb] -- command args...
#        (default limit 27 GB; the container limit is 32 GB; checks every 0.2 s and
#        kills at once, so the overshoot stays well under 1 GB)
#
# Watches the container's anonymous (non-reclaimable) memory in memory.stat. File
# cache from reading model files is not counted: the kernel can drop it, so it
# does not cause the out-of-memory crash.
set -u
LIMIT_GB=27
if [ "${1:-}" != "--" ]; then LIMIT_GB=$1; shift; fi
[ "${1:-}" = "--" ] && shift
LIMIT=$((LIMIT_GB * 1024 * 1024 * 1024))

"$@" &
PID=$!
peak=0
while kill -0 $PID 2>/dev/null; do
  anon=$(awk '$1 == "anon" {print $2}' /sys/fs/cgroup/memory.stat)
  [ "$anon" -gt "$peak" ] && peak=$anon
  if [ "$anon" -gt "$LIMIT" ]; then
    echo "memguard: memory $((anon / 1024 / 1024 / 1024)) GB > ${LIMIT_GB} GB, stopping the run" >&2
    # kill at once: memory can grow ~0.5 GB/s while loading, so a grace period could overshoot 32 GB
    pkill -KILL -P $PID 2>/dev/null; kill -KILL $PID 2>/dev/null
    wait $PID 2>/dev/null
    echo "memguard: peak $((peak / 1024 / 1024 / 1024)) GB" >&2
    exit 137
  fi
  sleep 0.2
done
wait $PID
code=$?
echo "memguard: peak $((peak / 1024 / 1024 / 1024)) GB of anonymous memory (limit ${LIMIT_GB} GB)" >&2
exit $code
