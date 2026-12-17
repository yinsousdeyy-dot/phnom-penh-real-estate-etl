# Being Aware: Real Development vs. This Study Case

## Part 1: The Big Picture (Short Reality Check)

**Yes, this setup is honestly complicated — and your instinct is right.** In a real company, no data engineer would manually install Hadoop, YARN, and Apache Hive inside VirtualBox on a laptop just to handle a few hundred or even a few hundred thousand rental listings. At this data size, a real team would simply use Python with PostgreSQL (or DuckDB) and a lightweight scheduler, taking ten minutes instead of an hour. The only reason our project feels heavy is that it is a **3-in-1 university study case** running for **$0**: it squeezes a full enterprise-style stack onto one local machine so you can see and touch every layer yourself for your Data Engineering, Data Visualization, and Statistics courses.

**In real-world jobs, the *ideas* are 100% the same, even though the *tools* are much easier.** Real data engineers work every single day with the exact concepts you already built here: ETL pipelines, Apache Airflow scheduling, Medallion layers (Bronze, Silver, Gold), a Star Schema warehouse, automated data quality checks, least-privilege RBAC security, Docker, Git pull requests, and automated tests. The big difference is that companies almost never install Hadoop or Hive by hand on a VM (except at older banks or telecoms with legacy on-premise servers). Instead, a cloud or platform team provides **managed services** — such as AWS S3 or Google Cloud Storage instead of HDFS, Spark/Databricks/BigQuery/Snowflake instead of manual Hive and YARN, and Terraform instead of clicking through installers — so individual data engineers rarely set up the whole server alone and can focus on data pipelines, SQL, and business quality.

**How to handle this smartly (and explain it to lecturers):** Keep your day-to-day work simple by leaving `ENABLE_HADOOP_HIVE=false` on personal laptops and using the full Ubuntu + Hadoop + Hive VM mainly for shared runs and demo day. Even better, if a lecturer asks, *"Why did you use Hadoop and Hive for such a small dataset?"*, you now have a senior-level answer: *"We used local Hadoop and Hive to prove the distributed Medallion architecture at zero cost for this study case. In real production at this scale we would keep only PostgreSQL/DuckDB, and once data grew to hundreds of gigabytes or terabytes we would move the lake layer to managed cloud storage like S3 or GCS with Spark, BigQuery, or Snowflake."*

---

## Part 2: Ubuntu Server in This Study Case (Full Awareness)

### 1. What Ubuntu Server Is & Its Key Features

**Ubuntu Server** is a free, open-source Linux operating system built specifically to run backend services (databases, data pipelines, web apps, and big-data tools). Unlike Windows or Ubuntu Desktop, it has **no graphical desktop** (no icons, taskbar, or browser) — you control everything through clean text commands over SSH.

| Feature | What It Means in Simple Words | How It Helps Our Project |
| :--- | :--- | :--- |
| **Command-line only (no GUI)** | Uses only `~300–500 MB` RAM when idle (vs. `3–4 GB` for a desktop OS). | Leaves almost all `16 GB` VM RAM free for Docker, Airflow, Hadoop, and Hive. |
| **Long-Term Support (LTS)** | `22.04` and `24.04 LTS` get 5 years of free security and stability updates. | Reliable, predictable base with huge community help and tutorials. |
| **Native Linux environment** | Linux paths (`/`), bash scripts, POSIX permissions, and native Docker. | Hadoop, YARN, Hive, and Airflow are built for Linux first — no Windows hacks (`winutils.exe`, `hadoop.dll`, or CRLF bugs). |
| **Package manager (`apt`)** | One command installs or updates software cleanly. | Easy setup of OpenJDK 8 & 11, Python, Git, SSH, and UFW (`setup_ubuntu_hadoop_hive.sh`). |
| **Built-in security & networking** | Comes with `OpenSSH`, `UFW` firewall, and strict user/group permissions (`chmod`). | Lets us enforce SSH-key login and restrict ports to our team LAN and Docker bridge only. |
| **Service management (`systemd`)** | Manages background programs (start, stop, restart, auto-boot, logs). | Keeps Docker, Hadoop, and Hive cleanly managed across reboots. |
| **VM & snapshot friendly** | Runs smoothly inside VirtualBox with headless mode and snapshots. | We can freeze a working state (`01-ubuntu-base`, `02-docker-hadoop-ok`, `03-demo-ready`) and undo mistakes in 30 seconds. |

### 2. How It Works in Our Project

Your Windows host PC provides the **real hardware** (CPU, 32 GB RAM, SSD, Wi-Fi). **VirtualBox** acts as a hypervisor that slices off a **virtual computer** (4–6 vCPUs, 16 GB RAM, 80 GB virtual disk, virtual network card). **Ubuntu Server** runs inside that virtual computer, listening on its own IP address and hosting both our **Docker containers** and our **native Hadoop/Hive stack** side by side:

```mermaid
flowchart TB
    TEAM["4 Teammate Laptops + Host Browser\nSSH (:22), Airflow (:8080), Power BI (:5432), HDFS (:9870)"]

    subgraph HOST["Host Windows PC (32 GB RAM, Real CPU & SSD)"]
        subgraph VBOX["VirtualBox Hypervisor (Virtual 16 GB RAM, 4-6 vCPU, 80 GB Disk)"]
            subgraph UB["Ubuntu Server LTS (Linux Kernel, SSH :22, UFW Firewall)"]
                DK["Docker Engine\nPostgreSQL (:5432) + Airflow (:8080)\n(Bridge network: 172.16.0.0/12)"]
                HV["Native JVM Data Lake\nHadoop HDFS (:9870) & YARN (:8088) [Java 11]\nApache HiveServer2 (:10000) [Java 8]"]
                DK <-->|"WebHDFS / Thrift"| HV
            end
        end
    end

    TEAM -->|"LAN / NAT / Tailscale"| UB
```

When a teammate opens `http://<VM_IP>:8080` or connects Power BI to `<VM_IP>:5432`, Ubuntu's **UFW firewall** checks if the IP and port are allowed, then passes the request straight to the right service (Airflow, PostgreSQL, HDFS, YARN, or Hive).

### 3. Clear Reasons Why We Used Ubuntu Server Here

1. **$0 cost:** No credit card, no surprise AWS/GCP bill, and no expired free trial right before demo day.
2. **Real Linux compatibility:** Hadoop 3.3.6, Hive 3.1.3, and Apache Airflow run cleanly on Linux without fragile Windows workarounds.
3. **Safe isolation:** Every experiment, firewall rule, and package install stays inside the VM — your real Windows laptop stays clean and cannot be broken.
4. **One shared server for 5 developers:** Instead of forcing 4 teammates with 8–16 GB laptops to install Hadoop, one 32 GB host runs the Ubuntu Server VM and everyone else connects lightly.
5. **Industry-standard OS:** Most real cloud servers (AWS EC2, Google Compute Engine, Azure VMs) run Linux — and Ubuntu is the most popular distribution.
6. **Course alignment:** Demonstrates real infrastructure, server administration, and distributed data-lake architecture for the CADT Data Engineering course.

### 4. What We Learned by Using Ubuntu Server (Skills Checklist)

- **Linux command line & navigation:** working comfortably without a mouse (`ls`, `cd`, `nano`, `grep`, `tail`, `df -h`, `htop`, `chmod`).
- **Remote access & SSH security:** connecting from Windows PowerShell, creating ED25519 SSH keys, managing `authorized_keys`, and disabling root/password login.
- **Networking & firewalls:** understanding IP addresses, ports (`22, 5432, 8080, 8088, 9000, 9864, 9870, 10000, 8501`), Bridged vs. NAT port forwarding, UFW rules, and Docker's internal bridge (`172.16.0.0/12`).
- **Storage & disk awareness:** dynamic virtual disks, LVM partitioning (`lvextend` / `resize2fs`), and checking disk space before Docker/HDFS fills it up.
- **Runtime & version management:** running **two Java versions side by side** (Java 11 for Hadoop, Java 8 for Hive 3.1.3) and resolving library conflicts (like the Hive/Hadoop Guava jar mismatch).
- **Container vs. native hosting:** deploying official Docker Engine + Docker Compose alongside native JVM services, and connecting them cleanly.
- **Process lifecycle & automation:** bash scripting, Unix `LF` vs. Windows `CRLF` line endings, PID tracking (`manage_ubuntu_services.sh`), `jps`, log inspection, and `systemd` auto-start.
- **Backup & disaster recovery:** taking VirtualBox milestone snapshots, automating `pg_dump` backups (`backup_warehouse.py`), and replaying raw data from HDFS Bronze.
- **Team hosting & troubleshooting:** diagnosing real errors (port conflicts, firewall blocks, IP changes, service warmup times, and memory limits).

### 5. Advantages & Disadvantages of Ubuntu Server Hosting (in VirtualBox)

| Advantages (Pros) | Disadvantages (Cons) |
| :--- | :--- |
| **100% free** (`$0`) — no cloud billing risk. | **Not 24/7** — stops whenever the host laptop sleeps, restarts, or goes offline. |
| **Instant rollback** with VirtualBox snapshots (great for demos). | **Heavy on the host PC** — reserves up to `16 GB` RAM and `80 GB` disk on one laptop. |
| **Full admin control** (root/sudo access to configure anything). | **Single point of failure** — if the host laptop is absent or crashes, teammates lose the shared server. |
| **Works offline** on a local LAN or mobile hotspot (no slow internet during class demo). | **Dynamic IP & Wi-Fi limits** — IP changes when switching routers; strict campus Wi-Fi can block Bridged mode. |
| **Builds deep, practical Linux & DevOps skills.** | **More manual setup & maintenance** — ~60–75 min initial setup, plus manual restarts/updates. |
| **Zero Windows compatibility bugs** for Hadoop, Hive, and Airflow. | **Cannot scale to real big data** — single-machine pseudo-distributed mode is for learning, not terabytes. |

### 6. Balanced Awareness: When to Use It vs. When NOT to Use It (Learning Case)

- **Why you SHOULD use it (for learning):**
  - You want to **understand what happens under the hood** (Linux, SSH, ports, firewalls, HDFS, Hive, Docker) instead of treating the cloud like a magic box.
  - Your team has a **$0 budget** and at least one laptop with `16–32 GB` RAM.
  - Your course or lecturer explicitly asks to see **Ubuntu Server, Hadoop HDFS/YARN, Hive, and Airflow** running live.
  - You want **full offline demo reliability** in a classroom with weak internet.
- **Why you should NOT use it:**
  - Your team needs a **24/7 always-on service** for real users or a long-term automated scraper while laptops are closed.
  - Every developer on the team has only an **8 GB RAM** laptop.
  - The project goal is purely **SQL, Power BI, or Statistics** — spending hours on VM/Hadoop setup steals time from analysis.
  - You are handling **real sensitive/private customer data** in production (requires professional cloud/enterprise security, not a student VM).
  - Your data is actually growing to **hundreds of GB or TB** (needs a real multi-node cluster or managed cloud storage).

### 7. How to Handle Ubuntu Server Properly (Short Golden Rules)

*(For exact commands, see [ubuntu_virtualbox_setup.md](./ubuntu_virtualbox_setup.md) and [MAINTENANCE.md](./MAINTENANCE.md).)*

1. **Run it in Headless Start** in VirtualBox and always connect via **SSH** from PowerShell (saves RAM and lets you copy-paste cleanly).
2. **Shut down cleanly — never pull the plug:** run `./scripts/manage_ubuntu_services.sh stop` then `sudo shutdown -h now` so HDFS, Derby, and PostgreSQL do not corrupt.
3. **Snapshot before risky edits:** keep `01-ubuntu-base`, `02-docker-hadoop-ok`, and `03-demo-ready` clean.
4. **Protect the network:** keep `UFW` enabled (team LAN + Docker `172.16.0.0/12` only), use SSH keys, and **never** expose Hadoop/Hive ports to the public internet.
5. **Back up before demos:** run `python scripts/backup_warehouse.py` and keep `data/powerbi/*.csv` updated as an offline fallback for Streamlit and Power BI.
6. **Watch health & disk space:** check `python scripts/test_ubuntu_connections.py`, `docker compose ps`, `df -h`, and `htop` weekly.
7. **Keep the VM updated:** run `sudo apt-get update && sudo apt-get upgrade -y` occasionally (and take a snapshot first before demo week).

### 8. Other Ways Instead of Ubuntu Server in VirtualBox (Alternatives)

If you didn't want to use Ubuntu Server in VirtualBox, here are the main alternatives and why teams choose them:

| Alternative | How It Works | Why Choose It | Main Tradeoff | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **1. Docker Desktop only (WSL 2)** | Runs `postgres` and `airflow` containers directly on Windows/Mac (no VirtualBox). | Much faster setup; shares RAM dynamically; already works with our `docker-compose.yml`. | Hadoop/Hive in Docker on Windows is heavy/fragile; still stops when laptop sleeps. | Daily ETL coding (`ENABLE_HADOOP_HIVE=false`). |
| **2. WSL 2 (Ubuntu inside Windows)** | Runs a real Ubuntu Linux terminal inside Windows without a heavy VM. | Installs in ~2 minutes; lighter RAM usage; easy file sharing with Windows. | Harder to share as a clean standalone IP server with 4 teammates; no easy VirtualBox snapshots. | Solo Linux/Python development on Windows. |
| **3. PostgreSQL / DuckDB only (no Hadoop/Hive)** | Drops Hadoop, YARN, and Hive completely; keeps Python + Postgres/DuckDB + Power BI/Streamlit. | Simplest, fastest, easiest to maintain for datasets under millions of rows. | Does not show HDFS/YARN/Hive if required by the course rubric. | Real-world small/medium production projects. |
| **4. Cloud Linux VM** *(AWS EC2, GCP, Azure, DigitalOcean)* | Rent an Ubuntu Server in a cloud data center instead of VirtualBox. | True **24/7 uptime**, static IP, teammates connect from anywhere without one person's laptop. | Needs credit card / student credits; costs money if left running; requires strict firewall discipline. | Always-on team staging or remote classes. |
| **5. Managed Cloud Data Stack** *(S3/GCS + BigQuery / Snowflake / Databricks + Supabase/Neon + Cloud Composer)* | Cloud provider manages all servers, storage, scaling, backups, and security automatically. | **Industry standard** for real companies; zero OS maintenance; scales to petabytes. | Hides Linux/HDFS internals while learning; requires cloud account & can generate bills. | Real production data engineering teams. |
| **6. Spare PC / Lab Server / Mini PC** | Install Ubuntu Server directly on a dedicated physical machine in a lab or home. | Always on without draining a teammate's laptop battery or RAM; no VirtualBox overhead. | Requires extra physical hardware and stable electricity/internet. | Long-running university lab projects. |

*(Quick bonus — why **Ubuntu** instead of another Linux server like Debian, Rocky Linux, or AlmaLinux? All of them work well, because Linux is Linux. **Ubuntu Server** has the biggest beginner-friendly community and official support for Docker, Java, and Hadoop; **Debian** is slightly leaner; **Rocky/AlmaLinux** are used mostly in large enterprises that follow Red Hat Enterprise Linux.)*

### 9. Ready-Made Summary for Lecturer Q&A

> *"We used Ubuntu Server inside VirtualBox because it gives our 5-person team a free, isolated, industry-standard Linux environment where Docker, Airflow, Hadoop, and Hive run natively and can be rolled back with snapshots. We also know its limits — it is not 24/7 and depends on one host laptop — so for everyday coding we use lightweight Docker/CSV profiles, and in a real production company we would move to a managed cloud stack like S3/GCS with BigQuery, Snowflake, or Databricks (or a cloud VM for always-on hosting)."*
