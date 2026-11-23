#!/usr/bin/env bash
# Sample host + sandbox-inner docker stats while an experiment runs.
# Usage:
#   ./pipeline_v0/scripts/monitor_docker.sh [out_dir] [interval_sec]
#   Stop with Ctrl+C or kill the PID written to out_dir/monitor.pid
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT_DIR="${1:-$ROOT/pipeline_v0/results/monitor_$(date -u +%Y%m%d_%H%M%S)}"
INTERVAL="${2:-5}"
mkdir -p "$OUT_DIR"

STATS_CSV="$OUT_DIR/docker_stats.csv"
INNER_CSV="$OUT_DIR/docker_stats_inner.csv"
META="$OUT_DIR/monitor_meta.txt"
PID_FILE="$OUT_DIR/monitor.pid"

{
  echo "started_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "interval_sec=$INTERVAL"
  echo "host=$(hostname)"
  echo "out_dir=$OUT_DIR"
} > "$META"

echo "ts,name,cpu_perc,mem_usage,mem_perc,net_io,block_io" > "$STATS_CSV"
echo "ts,name,cpu_perc,mem_usage,mem_perc,net_io,block_io" > "$INNER_CSV"
echo $$ > "$PID_FILE"
echo "monitor pid=$$ out=$OUT_DIR interval=${INTERVAL}s"

cleanup() {
  echo "stopped_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)" >> "$META"
  rm -f "$PID_FILE"
}
trap cleanup EXIT INT TERM

sample_once() {
  local ts csv
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  csv="$1"
  shift
  # Remaining args: docker command prefix, e.g. docker   OR  docker exec chaos-eater-sandbox docker
  if ! "$@" stats --no-stream --format "{{.Name}},{{.CPUPerc}},{{.MemUsage}},{{.MemPerc}},{{.NetIO}},{{.BlockIO}}" 2>/dev/null \
    | while IFS= read -r line; do
        echo "${ts},${line}"
      done >> "$csv"
  then
    echo "${ts},ERROR,n/a,n/a,n/a,n/a,n/a" >> "$csv"
  fi
}

while true; do
  sample_once "$STATS_CSV" docker
  if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx 'chaos-eater-sandbox'; then
    sample_once "$INNER_CSV" docker exec chaos-eater-sandbox docker
  fi
  sleep "$INTERVAL"
done
