#!/usr/bin/env bash
# ============================================================================
# setup_ubuntu_hadoop_hive.sh
# Bootstrap script for Ubuntu Server 22.04/24.04 LTS (VirtualBox VM)
# Installs & configures:
#   - OpenJDK 11 + Passwordless SSH
#   - Apache Hadoop 3.3.6 (HDFS + YARN Pseudo-Distributed Mode)
#   - Apache Hive 3.1.3 (Metastore + HiveServer2 on port 10000)
#   - Medallion HDFS directories (/phnom_penh/bronze, /silver, /gold)
#
# Run on Ubuntu Server as your normal sudo user (e.g., Pa Borey / Ann Pengny):
#   chmod +x scripts/setup_ubuntu_hadoop_hive.sh
#   ./scripts/setup_ubuntu_hadoop_hive.sh
# ============================================================================

set -euo pipefail

HADOOP_VERSION="3.3.6"
HIVE_VERSION="3.1.3"
HADOOP_DIR="/opt/hadoop"
HIVE_DIR="/opt/hive"
RUN_USER="${USER}"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

download_with_fallback() {
    local primary_url="$1"
    local archive_url="$2"
    local dest="$3"
    if wget -q --tries=2 --timeout=30 "${primary_url}" -O "${dest}"; then
        return 0
    fi
    echo "Primary mirror unavailable; retrying from Apache archive: ${archive_url}"
    wget -q --tries=2 --timeout=30 "${archive_url}" -O "${dest}"
}

echo "=== [1/7] Installing OpenJDK 11 (Hadoop) + OpenJDK 8 (Hive 3.1.3), SSH, curl, git, Python tools ==="
sudo apt-get update -y
sudo apt-get install -y openjdk-11-jdk openjdk-8-jdk openssh-server openssh-client curl wget git python3-pip python3-venv

JAVA_HOME_PATH="$(dirname "$(dirname "$(readlink -f "$(command -v java)")")")"
if [ -d /usr/lib/jvm/java-11-openjdk-amd64 ]; then
    JAVA_HOME_PATH="/usr/lib/jvm/java-11-openjdk-amd64"
fi
HIVE_JAVA_HOME="/usr/lib/jvm/java-8-openjdk-amd64"
if [ ! -d "${HIVE_JAVA_HOME}" ]; then
    HIVE_JAVA_HOME="$(dirname "$(dirname "$(readlink -f /usr/lib/jvm/java-8-openjdk-*/bin/java | head -n 1)")" 2>/dev/null || echo "${JAVA_HOME_PATH}")"
fi
echo "Detected Hadoop JAVA_HOME=${JAVA_HOME_PATH}"
echo "Detected Hive   JAVA_HOME=${HIVE_JAVA_HOME}"

echo "=== [2/7] Configuring passwordless SSH for localhost (required by Hadoop) ==="
sudo systemctl enable --now ssh
if [ ! -f "${HOME}/.ssh/id_rsa" ]; then
    ssh-keygen -t rsa -P "" -f "${HOME}/.ssh/id_rsa"
fi
cat "${HOME}/.ssh/id_rsa.pub" >> "${HOME}/.ssh/authorized_keys"
sort -u "${HOME}/.ssh/authorized_keys" -o "${HOME}/.ssh/authorized_keys"
chmod 700 "${HOME}/.ssh"
chmod 600 "${HOME}/.ssh/authorized_keys"
ssh -o StrictHostKeyChecking=no localhost "echo 'Passwordless SSH to localhost OK'"

echo "=== [3/7] Downloading & installing Apache Hadoop ${HADOOP_VERSION} ==="
if [ ! -d "${HADOOP_DIR}" ]; then
    download_with_fallback \
        "https://downloads.apache.org/hadoop/common/hadoop-${HADOOP_VERSION}/hadoop-${HADOOP_VERSION}.tar.gz" \
        "https://archive.apache.org/dist/hadoop/common/hadoop-${HADOOP_VERSION}/hadoop-${HADOOP_VERSION}.tar.gz" \
        /tmp/hadoop.tar.gz
    sudo tar -xzf /tmp/hadoop.tar.gz -C /opt
    sudo mv "/opt/hadoop-${HADOOP_VERSION}" "${HADOOP_DIR}"
    sudo chown -R "${RUN_USER}:${RUN_USER}" "${HADOOP_DIR}"
    rm -f /tmp/hadoop.tar.gz
fi

echo "=== [4/7] Configuring Hadoop XML files (HDFS + WebHDFS + YARN) ==="
mkdir -p "${HOME}/hadoop_data/namenode" "${HOME}/hadoop_data/datanode"

cat > "${HADOOP_DIR}/etc/hadoop/hadoop-env.sh" <<EOF
export JAVA_HOME=${JAVA_HOME_PATH}
export HADOOP_HOME=${HADOOP_DIR}
export HDFS_NAMENODE_USER=${RUN_USER}
export HDFS_DATANODE_USER=${RUN_USER}
export HDFS_SECONDARYNAMENODE_USER=${RUN_USER}
export YARN_RESOURCEMANAGER_USER=${RUN_USER}
export YARN_NODEMANAGER_USER=${RUN_USER}
EOF

cat > "${HADOOP_DIR}/etc/hadoop/core-site.xml" <<EOF
<configuration>
  <property>
    <name>fs.defaultFS</name>
    <value>hdfs://0.0.0.0:9000</value>
  </property>
  <property>
    <name>hadoop.proxyuser.${RUN_USER}.hosts</name>
    <value>*</value>
  </property>
  <property>
    <name>hadoop.proxyuser.${RUN_USER}.groups</name>
    <value>*</value>
  </property>
</configuration>
EOF

cat > "${HADOOP_DIR}/etc/hadoop/hdfs-site.xml" <<EOF
<configuration>
  <property>
    <name>dfs.replication</name>
    <value>1</value>
  </property>
  <property>
    <name>dfs.namenode.name.dir</name>
    <value>file://${HOME}/hadoop_data/namenode</value>
  </property>
  <property>
    <name>dfs.datanode.data.dir</name>
    <value>file://${HOME}/hadoop_data/datanode</value>
  </property>
  <property>
    <name>dfs.namenode.http-address</name>
    <value>0.0.0.0:9870</value>
  </property>
  <property>
    <name>dfs.datanode.http.address</name>
    <value>0.0.0.0:9864</value>
  </property>
  <property>
    <name>dfs.webhdfs.enabled</name>
    <value>true</value>
  </property>
  <!-- PRIVATE LAB NETWORK ONLY: never expose ports 9870/9864/9000 to the public internet -->
  <property>
    <name>dfs.permissions.enabled</name>
    <value>false</value>
  </property>
</configuration>
EOF

cat > "${HADOOP_DIR}/etc/hadoop/mapred-site.xml" <<EOF
<configuration>
  <property>
    <name>mapreduce.framework.name</name>
    <value>yarn</value>
  </property>
  <property>
    <name>yarn.app.mapreduce.am.env</name>
    <value>HADOOP_MAPRED_HOME=${HADOOP_DIR}</value>
  </property>
  <property>
    <name>mapreduce.map.env</name>
    <value>HADOOP_MAPRED_HOME=${HADOOP_DIR}</value>
  </property>
  <property>
    <name>mapreduce.reduce.env</name>
    <value>HADOOP_MAPRED_HOME=${HADOOP_DIR}</value>
  </property>
</configuration>
EOF

cat > "${HADOOP_DIR}/etc/hadoop/yarn-site.xml" <<EOF
<configuration>
  <property>
    <name>yarn.nodemanager.aux-services</name>
    <value>mapreduce_shuffle</value>
  </property>
  <property>
    <name>yarn.resourcemanager.webapp.address</name>
    <value>0.0.0.0:8088</value>
  </property>
  <property>
    <name>yarn.nodemanager.resource.memory-mb</name>
    <value>6144</value>
  </property>
  <property>
    <name>yarn.scheduler.maximum-allocation-mb</name>
    <value>4096</value>
  </property>
  <property>
    <name>yarn.nodemanager.vmem-check-enabled</name>
    <value>false</value>
  </property>
</configuration>
EOF

echo "=== [5/7] Downloading & installing Apache Hive ${HIVE_VERSION} ==="
if [ ! -d "${HIVE_DIR}" ]; then
    download_with_fallback \
        "https://downloads.apache.org/hive/hive-${HIVE_VERSION}/apache-hive-${HIVE_VERSION}-bin.tar.gz" \
        "https://archive.apache.org/dist/hive/hive-${HIVE_VERSION}/apache-hive-${HIVE_VERSION}-bin.tar.gz" \
        /tmp/hive.tar.gz
    sudo tar -xzf /tmp/hive.tar.gz -C /opt
    sudo mv "/opt/apache-hive-${HIVE_VERSION}-bin" "${HIVE_DIR}"
    sudo chown -R "${RUN_USER}:${RUN_USER}" "${HIVE_DIR}"
    rm -f /tmp/hive.tar.gz

    # Fix known Guava version conflict between Hive 3.1.3 and Hadoop 3.3.6
    rm -f "${HIVE_DIR}/lib/guava-"*.jar
    cp "${HADOOP_DIR}/share/hadoop/common/lib/guava-"*.jar "${HIVE_DIR}/lib/"
fi

# Pin Hive 3.1.3 to OpenJDK 8 (avoids Java 11 URLClassLoader incompatibility)
cat > "${HIVE_DIR}/conf/hive-env.sh" <<EOF
export JAVA_HOME=${HIVE_JAVA_HOME}
export HADOOP_HOME=${HADOOP_DIR}
export HIVE_CONF_DIR=${HIVE_DIR}/conf
EOF

cat > "${HIVE_DIR}/conf/hive-site.xml" <<EOF
<configuration>
  <property>
    <name>hive.metastore.warehouse.dir</name>
    <value>/user/hive/warehouse</value>
  </property>
  <property>
    <name>hive.server2.thrift.bind.host</name>
    <value>0.0.0.0</value>
  </property>
  <property>
    <name>hive.server2.thrift.port</name>
    <value>10000</value>
  </property>
  <!-- PRIVATE LAB NETWORK ONLY: never expose port 10000 to the public internet -->
  <property>
    <name>hive.server2.authentication</name>
    <value>NONE</value>
  </property>
  <property>
    <name>javax.jdo.option.ConnectionURL</name>
    <value>jdbc:derby:;databaseName=${HOME}/hive_metastore_db;create=true</value>
  </property>
</configuration>
EOF

# Persist environment variables into ~/.bashrc once
if ! grep -q "PHNOM_PENH_HADOOP_ENV" "${HOME}/.bashrc"; then
cat >> "${HOME}/.bashrc" <<EOF

# PHNOM_PENH_HADOOP_ENV
export JAVA_HOME=${JAVA_HOME_PATH}
export HADOOP_HOME=${HADOOP_DIR}
export HIVE_HOME=${HIVE_DIR}
export PATH=\$PATH:\$HADOOP_HOME/bin:\$HADOOP_HOME/sbin:\$HIVE_HOME/bin
EOF
fi

export JAVA_HOME="${JAVA_HOME_PATH}"
export HADOOP_HOME="${HADOOP_DIR}"
export HIVE_HOME="${HIVE_DIR}"
export PATH="${PATH}:${HADOOP_DIR}/bin:${HADOOP_DIR}/sbin:${HIVE_DIR}/bin"

echo "=== [6/7] Formatting HDFS (if new), starting HDFS/YARN & creating Medallion zones ==="
if [ ! -d "${HOME}/hadoop_data/namenode/current" ]; then
    hdfs namenode -format -force
fi

start-dfs.sh
start-yarn.sh

hdfs dfs -mkdir -p /tmp /user/hive/warehouse
hdfs dfs -mkdir -p /phnom_penh/bronze/web /phnom_penh/bronze/survey /phnom_penh/silver /phnom_penh/gold/yarn_district_summary
hdfs dfs -chmod g+w /tmp /user/hive/warehouse
hdfs dfs -chmod -R 775 /phnom_penh

echo "=== [7/7] Initializing Hive Metastore & starting HiveServer2 (:10000) ==="
if [ ! -d "${HOME}/hive_metastore_db" ]; then
    schematool -dbType derby -initSchema
fi

chmod +x "${PROJECT_DIR}/scripts/manage_ubuntu_services.sh" 2>/dev/null || true
nohup "${HIVE_DIR}/bin/hiveserver2" >> "${HOME}/hiveserver2.log" 2>&1 &
echo "$!" > "${HOME}/hiveserver2.pid"

echo "Waiting for HiveServer2 (port 10000) to become ready..."
for _ in $(seq 1 30); do
    if (echo >"/dev/tcp/127.0.0.1/10000") >/dev/null 2>&1; then
        echo "HiveServer2 is listening on port 10000."
        break
    fi
    sleep 2
done

if [ -f "${PROJECT_DIR}/sql/05_hive_datalake.hql" ]; then
    beeline -u "jdbc:hive2://localhost:10000/default" -n "${RUN_USER}" -f "${PROJECT_DIR}/sql/05_hive_datalake.hql" || \
        echo "Note: HiveServer2 may still be warming up; re-run: beeline -u jdbc:hive2://localhost:10000/default -n ${RUN_USER} -f sql/05_hive_datalake.hql"
fi

# Open ports if UFW firewall is active
if command -v ufw >/dev/null 2>&1 && sudo ufw status | grep -q "Status: active"; then
    for port in 22 5432 8080 8088 9000 9864 9870 10000 8501; do
        sudo ufw allow "${port}/tcp"
    done
fi

VM_IP="$(hostname -I | awk '{print $1}')"
echo ""
echo "============================================================================"
echo "Ubuntu Server + Hadoop + YARN + Hive Bootstrap COMPLETE!"
echo "  Ubuntu VM IP      : ${VM_IP}"
echo "  Hadoop NameNode   : http://${VM_IP}:9870"
echo "  YARN ResourceMgr  : http://${VM_IP}:8088"
echo "  HiveServer2 JDBC  : jdbc:hive2://${VM_IP}:10000/phnom_penh_lake"
echo ""
echo "Set these in your .env file (use host.docker.internal inside Docker Airflow):"
echo "  ENABLE_HADOOP_HIVE=true"
echo "  UBUNTU_SERVER_HOST=${VM_IP}"
echo "  HDFS_NAMENODE_HOST=${VM_IP}"
echo "  HDFS_USER=${RUN_USER}"
echo "  YARN_RM_HOST=${VM_IP}"
echo "  HIVE_HOST=${VM_IP}"
echo "  HIVE_USER=${RUN_USER}"
echo "============================================================================"
