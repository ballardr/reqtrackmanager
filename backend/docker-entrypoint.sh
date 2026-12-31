#!/bin/sh
# Backend container entrypoint.
#
# Runs uvicorn with BACKEND_WORKERS worker processes (default 4); workers coordinate through
# app/services/process_coordination.py (startup lock, leader election) and app/services/pubsub.py (LISTEN/NOTIFY).
# The parent replaces a worker that does not answer its health check within BACKEND_WORKER_HEALTH_TIMEOUT seconds
# (default 30), dropping the requests that worker holds.
#
# Prometheus multi-process mode: each worker writes metrics to PROMETHEUS_MULTIPROC_DIR and /metrics aggregates them.
# The directory is emptied on every start, before any worker imports prometheus_client, so stale counts are not summed.
# The files are memory-mapped, and a write to one on a full disk kills the worker (SIGBUS), so they are kept in memory
# (about 1 MiB per worker) where the container has a writable /dev/shm.
set -e
if [ -z "${PROMETHEUS_MULTIPROC_DIR:-}" ]; then
    if [ -d /dev/shm ] && [ -w /dev/shm ]; then
        PROMETHEUS_MULTIPROC_DIR=/dev/shm/prometheus-multiproc
    else
        PROMETHEUS_MULTIPROC_DIR=/tmp/prometheus-multiproc
    fi
fi
export PROMETHEUS_MULTIPROC_DIR
rm -rf "$PROMETHEUS_MULTIPROC_DIR"
mkdir -p "$PROMETHEUS_MULTIPROC_DIR"
# Warn when the container's memory limit (cgroup v2, else v1) cannot hold the workers: about 0.8 GiB each (the heaviest request a worker has served stays in it), 0.6 GiB for
# each process preparing a large file in the background, and the parent (docs/deployment.md, "Sizing and memory limits"). The kernel would OOM-kill the backend under load, not at start.
workers="${BACKEND_WORKERS:-4}"
jobs="${BACKGROUND_JOB_PROCESSES:-1}"
limit=""
for file in "${MEMORY_LIMIT_FILE:-/sys/fs/cgroup/memory.max}" /sys/fs/cgroup/memory/memory.limit_in_bytes; do
    [ -r "$file" ] && { limit=$(cat "$file"); break; }
done
case "$limit" in
    ''|*[!0-9]*) ;;  # no limit ("max") or unreadable
    *)
        needed=$(( workers * 800 + jobs * 600 + 100 ))
        if [ $(( limit / 1048576 )) -lt "$needed" ]; then
            echo "WARNING: the memory limit is $(( limit / 1048576 )) MiB but $workers workers and $jobs background process(es) need about $needed MiB; lower BACKEND_WORKERS or raise BACKEND_MEM_LIMIT" >&2
        fi
        ;;
esac
# An empty value must mean "not set" (compose passes an empty string when an override is blank).
[ -n "${MALLOC_ARENA_MAX:-}" ] || unset MALLOC_ARENA_MAX
[ -n "${UVICORN_LIMIT_MAX_REQUESTS:-}" ] || unset UVICORN_LIMIT_MAX_REQUESTS
# A worker that crashes writes the stack of each of its threads (no values) to the log.
export PYTHONFAULTHANDLER=1
# `::` is dual-stack on Linux (accepts IPv4 and IPv6); 0.0.0.0 would be IPv4 only.
# One worker is served in-process, where uvicorn's `--host ::` ends up IPv6 only (asyncio sets IPV6_V6ONLY), so that
# case binds its own dual-stack socket (app/serve.py). Extra uvicorn arguments apply to the multi-worker path only.
# An idle connection is kept for 75 s (uvicorn's default is 5 s): a server that closes first resets requests that a
# client or reverse proxy is sending on a connection it still holds open.
# The health check allows 30 s (uvicorn's default is 5 s): a busy or memory-starved host can stall a working process
# for longer than 5 s, and replacing it fails requests that would have completed.
if [ "${BACKEND_WORKERS:-4}" -le 1 ]; then
    exec python -m app.serve
fi
exec uvicorn app.main:app --host :: --port 8000 --workers "${BACKEND_WORKERS:-4}" --timeout-keep-alive 75 \
    --timeout-worker-healthcheck "${BACKEND_WORKER_HEALTH_TIMEOUT:-30}" "$@"
