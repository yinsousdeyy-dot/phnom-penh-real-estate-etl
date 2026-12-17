#!/usr/bin/env bash
# ============================================================================
# manage_ubuntu_services.sh
# Start, stop, restart, or check status of Hadoop HDFS, YARN & Apache HiveServer2
# on Ubuntu Server (also usable by systemd — see docs/PERFORMANCE_AND_RELIABILITY.md).
#
# Usage:
#   ./scripts/manage_ubuntu_services.sh {start|stop|restart|status}
# ============================================================================

set -euo pipefail

export HADOOP_HOME="${HADOOP_HOME:-/opt/hadoop}"
export HIVE_HOME="${HIVE_HOME:-/opt/hive}"
export PATH="${PATH}:${HADOOP_HOME}/bin:${HADOOP_HOME}/sbin:${HIVE_HOME}/bin"

HIVE_PID_FILE="${HOME}/hiveserver2.pid"
HIVE_LOG_FILE="${HOME}/hiveserver2.log"

is_port_open() {
    local port="$1"
    (echo >"/dev/tcp/127.0.0.1/${port}") >/dev/null 2>&1
}

wait_for_port() {
    local name="$1"
    local port="$2"
    local max_wait="${3:-60}"
    local elapsed=0
    while [ "${elapsed}" -lt "${max_wait}" ]; do
        if is_port_open "${port}"; then
            echo "  [OK] ${name} listening on port ${port}"
            return 0
        fi
        sleep 2
        elapsed=$((elapsed + 2))
    done
    echo "  [WARN] ${name} did not open port ${port} within ${max_wait}s"
    return 1
}

start_services() {
    echo "=== Starting Hadoop HDFS, YARN & Apache HiveServer2 ==="
    "${HADOOP_HOME}/sbin/start-dfs.sh"
    "${HADOOP_HOME}/sbin/start-yarn.sh"
    wait_for_port "HDFS NameNode (WebHDFS)" 9870 40 || true
    wait_for_port "YARN ResourceManager" 8088 40 || true

    if [ -f "${HIVE_PID_FILE}" ] && kill -0 "$(cat "${HIVE_PID_FILE}")" 2>/dev/null; then
        echo "  [OK] HiveServer2 already running (PID $(cat "${HIVE_PID_FILE}"))"
    elif is_port_open 10000; then
        echo "  [OK] HiveServer2 already listening on port 10000"
    else
        echo "Starting HiveServer2 (log: ${HIVE_LOG_FILE})..."
        nohup "${HIVE_HOME}/bin/hiveserver2" >> "${HIVE_LOG_FILE}" 2>&1 &
        echo "$!" > "${HIVE_PID_FILE}"
        wait_for_port "Apache HiveServer2" 10000 60 || true
    fi
}

stop_services() {
    echo "=== Stopping Apache HiveServer2, YARN & Hadoop HDFS ==="
    if [ -f "${HIVE_PID_FILE}" ]; then
        local pid
        pid="$(cat "${HIVE_PID_FILE}")"
        if kill -0 "${pid}" 2>/dev/null; then
            echo "Stopping HiveServer2 (PID ${pid})..."
            kill "${pid}" || true
            sleep 3
            kill -0 "${pid}" 2>/dev/null && kill -9 "${pid}" || true
        fi
        rm -f "${HIVE_PID_FILE}"
    fi
    pkill -f "org.apache.hive.service.server.HiveServer2" 2>/dev/null || true

    "${HADOOP_HOME}/sbin/stop-yarn.sh" || true
    "${HADOOP_HOME}/sbin/stop-dfs.sh" || true
}

status_services() {
    echo "=== Phnom Penh Data Lake Service Status ==="
    for item in "HDFS NameNode:9870" "HDFS DataNode:9864" "YARN ResourceManager:8088" "Apache HiveServer2:10000"; do
        local label="${item%%:*}"
        local port="${item##*:}"
        if is_port_open "${port}"; then
            echo "  [UP]   ${label} (:${port})"
        else
            echo "  [DOWN] ${label} (:${port})"
        fi
    done
    if command -v jps >/dev/null 2>&1; then
        echo ""
        echo "Running Java daemons (jps):"
        jps || true
    fi
}

case "${1:-status}" in
    start)
        start_services
        ;;
    stop)
        stop_services
        ;;
    restart)
        stop_services
        start_services
        ;;
    status)
        status_services
        ;;
    *)
        echo "Usage: $0 {start|stop|restart|status}"
        exit 2
        ;;
esac
