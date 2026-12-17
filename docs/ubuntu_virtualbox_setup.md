# Prepare & Set Up Ubuntu Server in VirtualBox (Step-by-Step)

**Project:** Phnom Penh Rental Market Intelligence (CADT DS-G2)  
**Who Should Follow This:** The central server host (recommended: **Pa Borey**, 32 GB RAM host PC) — plus any teammate building a backup VM  
**Total Time:** ~60–75 minutes (including downloads)  
**Last Updated:** 2026-12-17  

This guide walks you through **every single click and command** — from checking your Windows PC to having a working, secure, snapshotted **Ubuntu Server VM** running **Docker (PostgreSQL + Apache Airflow)**, **Hadoop (HDFS + YARN)**, and **Apache Hive** ready for all 5 developers.

```mermaid
flowchart LR
    P0["Phase 0\nPrepare & Download"] --> P1["Phase 1\nCreate VM"]
    P1 --> P2["Phase 2\nInstall Ubuntu"]
    P2 --> P3["Phase 3\nSSH & Firewall\n+ Snapshot 1"]
    P3 --> P4["Phase 4\nDocker + Postgres\n+ Airflow"]
    P4 --> P5["Phase 5\nHadoop + Hive\n+ Snapshot 2"]
    P5 --> P6["Phase 6\nVerify & Share\n+ Snapshot 3"]
```

---

## Phase 0: Preparation & Downloads (~15 min)

### 0.1 Check Your Host PC Hardware

| Resource | Recommended (Host PC) | Minimum (Backup / Test VM) | How to Check on Windows |
| :--- | :---: | :---: | :--- |
| **RAM** | **32 GB** *(give 16 GB to VM)* | **16 GB** *(give 8 GB to VM, close heavy apps)* | `Ctrl + Shift + Esc` → **Performance** → **Memory** |
| **CPU** | 8+ threads *(give 4–6 vCPU to VM)* | 4+ threads *(give 2–4 vCPU to VM)* | Same screen → **CPU** |
| **Virtualization** | **Enabled** (`VT-x` / `AMD-V`) | **Enabled** | Same screen → **CPU** → check bottom-right **`Virtualization: Enabled`** |
| **Free Disk Space** | **80–100 GB free** *(SSD preferred)* | **60 GB free** | File Explorer → **This PC** *(use `D:\` if `C:\` is low)* |
| **Internet** | Stable connection (downloads ~3.5 GB total) | Stable connection | ISO (~2.6 GB) + Docker images + Hadoop/Hive (~1 GB) |

> **If `Virtualization: Disabled`:** Restart your PC, enter BIOS/UEFI (`F2`, `F10`, `Del`, or `Esc` during startup), find **Intel Virtualization Technology (VT-x)** or **AMD-V / SVM Mode**, set it to **Enabled**, save, and reboot. VirtualBox cannot run 64-bit Ubuntu Server without it.

### 0.2 Download Two Files

1. **Oracle VirtualBox 7.x** (Windows hosts):  
   `https://www.virtualbox.org/wiki/Downloads` → download **Windows hosts** installer and run it (default options are fine; your Wi-Fi may disconnect for 2 seconds during install).
2. **Ubuntu Server 24.04 LTS** *(or 22.04 LTS)* ISO:  
   `https://ubuntu.com/download/server` → click **Download 24.04.x LTS** (file is `ubuntu-24.04.x-live-server-amd64.iso`, ~2.6 GB).  
   *Pick **Ubuntu Server** (command-line), **not** Ubuntu Desktop — Server uses far less RAM and leaves more memory for Docker, Hadoop, and Hive.*

*(Optional)* Check your downloaded ISO didn't corrupt in Windows PowerShell:
```powershell
Get-FileHash .\ubuntu-24.04*-live-server-amd64.iso -Algorithm SHA256
```
Compare the result with the `SHA256SUMS` file on the Ubuntu download page.

### 0.3 Decide Your Network Mode Before Starting

| Mode | Best When | How Teammates Connect |
| :--- | :--- | :--- |
| **Option A: Bridged Adapter** *(Recommended)* | All teammates are on the **same Wi-Fi / router / hotspot** (e.g., classroom or lab). | VM gets its own IP (e.g., `192.168.1.50`). Teammates connect directly — no port forwarding needed. |
| **Option B: NAT + Port Forwarding** | Only you are testing on your own PC, **or** strict campus Wi-Fi blocks Bridged mode. | You connect to `localhost` (e.g., `localhost:8080`, SSH `localhost:2222`). |
| **Option C: Add Tailscale** *(Bonus)* | Teammates are working from **different homes**. | Free private encrypted VPN between the VM and all 5 laptops (no router changes needed). |

---

## Phase 1: Create the Virtual Machine in VirtualBox (~5 min)

Open **Oracle VirtualBox** → click **New** (blue star icon):

### 1.1 Virtual Machine Name and Operating System
- **Name:** `phnom-penh-etl-server`
- **Folder:** `C:\VMs` *(or `D:\VMs` if `C:\` has less than 100 GB free — avoid OneDrive folders!)*
- **ISO Image:** Browse and select your downloaded `ubuntu-24.04.x-live-server-amd64.iso`
- **IMPORTANT — Check `[X] Skip Unattended Installation`!**  
  *(VirtualBox's automatic unattended installer sometimes skips OpenSSH or uses wrong defaults. Skipping it lets you follow the clean Ubuntu screens below.)*
- Click **Next**.

### 1.2 Hardware
- **Base Memory (RAM):** **`16384 MB`** (16 GB on a 32 GB host; use `8192 MB` if your host has 16 GB).
- **Processors (CPU):** **`4`** to **`6`** CPUs (stay inside the green bar; never put it in the red zone).
- **Enable EFI:** Leave unchecked (default BIOS works smoothly).
- Click **Next**.

### 1.3 Virtual Hard Disk
- Select **Create a Virtual Hard Disk Now**.
- **Disk Size:** **`80.00 GB`** (minimum `60 GB`).
- **Pre-allocate Full Size:** Leave **UNCHECKED** (dynamic disk starts small at ~5 GB and grows only as you add data/images).
- Click **Next** → review summary → click **Finish**.

### 1.4 Configure Network (and Clean Extras)
Select `phnom-penh-etl-server` → click **Settings** (yellow gear icon):

1. **System → Processor:** Confirm **Enable PAE/NX** is checked (optional, good default).
2. **Display:** Leave Video Memory at `16 MB` and **3D Acceleration OFF** (saves RAM on a server).
3. **Audio:** Uncheck **Enable Audio** (a server does not need sound).
4. **Network → Adapter 1:** Confirm **Enable Network Adapter** is checked, then choose:
   - **If using Option A (Bridged):** Set **Attached to:** **`Bridged Adapter`**, and in **Name:** select your active Wi-Fi or Ethernet card.
   - **If using Option B (NAT):** Keep **Attached to:** **`NAT`**, expand **Advanced** → click **Port Forwarding**, and add these 9 rules (leave *Host IP* and *Guest IP* blank):

     | Name | Protocol | Host Port | Guest Port | Service |
     | :--- | :---: | :---: | :---: | :--- |
     | `ssh` | TCP | `2222` | `22` | SSH (avoid clash with Windows) |
     | `postgres` | TCP | `5432` | `5432` | PostgreSQL Data Warehouse |
     | `airflow` | TCP | `8080` | `8080` | Apache Airflow Web UI |
     | `streamlit` | TCP | `8501` | `8501` | Streamlit Dashboard |
     | `yarn` | TCP | `8088` | `8088` | YARN ResourceManager UI |
     | `hdfs-ipc` | TCP | `9000` | `9000` | HDFS NameNode IPC |
     | `hdfs-dn` | TCP | `9864` | `9864` | HDFS DataNode HTTP (WebHDFS 307 upload) |
     | `hdfs-nn` | TCP | `9870` | `9870` | HDFS NameNode Web UI / WebHDFS |
     | `hive` | TCP | `10000` | `10000` | Apache HiveServer2 |

5. Click **OK** to save Settings.

---

## Phase 2: Install Ubuntu Server (~15 min)

Click **Start** (green arrow). Use **Arrow keys**, **Space** (to check boxes), and **Enter** (to confirm).  
*(If your mouse gets stuck inside the VM window, press **Right Ctrl** on your keyboard to release it.)*

Follow each installer screen in order:

| Screen | What to Choose | Why |
| :--- | :--- | :--- |
| **1. GRUB Menu** | `Try or Install Ubuntu Server` | Starts the installer. |
| **2. Language** | `English` | Matches guides & logs. |
| **3. Installer update** | `Continue without updating` | Faster; we update right after install. |
| **4. Keyboard** | `English (US)` → **Done** | Standard layout. |
| **5. Type of install** | **`Ubuntu Server`** *(NOT minimized)* | Includes `nano`, `curl`, `less`, and `git`-friendly helpers. |
| **6. Network connections** | Wait until `enp0s3` shows an IPv4 (e.g., `192.168.1.50` or `10.0.2.15`) → **Done** | Confirms internet works. |
| **7. Proxy address** | Leave **blank** → **Done** | Direct internet. |
| **8. Mirror address** | Keep default → **Done** | Standard Ubuntu mirror. |
| **9. Guided storage layout** | Select **`Use an entire disk`** → **UNCHECK `Set up this disk as an LVM group`** → **Done** → **Done** → **Continue** | **Very important!** Default LVM leaves ~half of your 80 GB disk unallocated and causes "disk full" errors during Docker builds. |
| **10. Profile setup** | Name: `Pa Borey` (or host name)<br>Server name: `pp-etl-server`<br>Username: `ubuntu` *(or `borey` — lowercase, no spaces)*<br>Password: *strong password (write it down safely)* | Creates your sudo admin account. |
| **11. Upgrade to Ubuntu Pro** | `Skip for now` → **Continue** | Free community edition is enough. |
| **12. SSH setup** | **`[X] Install OpenSSH server`** *(press Space!)* → **Done** | **CRITICAL!** Lets you copy-paste commands from Windows PowerShell and lets teammates connect. |
| **13. Featured server snaps** | **Leave ALL unchecked** *(do NOT check `docker` here!)* → **Done** | Snap Docker causes volume permission issues; we install official Docker Engine in Phase 4. |
| **14. Installing system** | Wait 5–10 minutes until button says **`Reboot Now`** → press **Enter** | Finishes installation. |
| **15. Remove installation medium** | Press **Enter** | VirtualBox automatically ejects the ISO. *(If it boots the installer again, go to **Devices → Optical Drives → Remove disk** and reboot.)* |

---

## Phase 3: First Boot, SSH Login & Base Hardening (~10 min)

### 3.1 Log In Once Inside VirtualBox to Get the IP Address
Wait for `pp-etl-server login:`, type your username and password *(note: Linux hides password characters as you type — just press Enter)*, then run:
```bash
hostname -I
df -h /
```
- Write down your **VM IP** (e.g., `192.168.1.50` for Bridged, or `10.0.2.15` for NAT).
- Confirm `df -h /` shows **~75–78G** total (meaning the whole 80 GB disk is active).

### 3.2 Switch to Windows PowerShell (Much Easier to Copy & Paste!)
Open **Windows PowerShell** on your Windows PC and connect via SSH:
- **Bridged mode:**
  ```powershell
  ssh <your-username>@192.168.1.50
  ```
- **NAT mode:**
  ```powershell
  ssh -p 2222 <your-username>@localhost
  ```
Type `yes` when asked about the host fingerprint, then enter your password. From now on, run all Ubuntu commands right inside this PowerShell window!

### 3.3 Update Ubuntu, Set Timezone & Install Basic Tools
```bash
sudo timedatectl set-timezone Asia/Phnom_Penh
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl wget gnupg git nano htop ufw python3-pip python3-venv
```
*(Setting `Asia/Phnom_Penh` keeps server logs and timestamps synced with Cambodia time.)*

### 3.4 Set Up SSH Keys (Recommended for You & Your 4 Teammates)
On **each developer's Windows laptop** (in a separate PowerShell window):
```powershell
# Generate a key once (press Enter 3 times to accept defaults)
if (!(Test-Path "$env:USERPROFILE\.ssh\id_ed25519")) { ssh-keygen -t ed25519 }

# Print the public key (safe to share — starts with "ssh-ed25519 ...")
Get-Content "$env:USERPROFILE\.ssh\id_ed25519.pub"
```
Paste each developer's `ssh-ed25519 ...` line into `~/.ssh/authorized_keys` on the Ubuntu VM:
```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
nano ~/.ssh/authorized_keys
# Paste 1 public key per line, then save: Ctrl+O, Enter, Ctrl+X
chmod 600 ~/.ssh/authorized_keys
```
Open a **new** PowerShell window and test `ssh <user>@<VM_IP>` — it should log in **without** asking for a password.  
*(Only **after** key login works, optionally disable password login for extra security:)*
```bash
sudo sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config
sudo sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication no/' /etc/ssh/sshd_config
sudo systemctl reload ssh
```

### 3.5 Configure UFW Firewall (Allow Team LAN + Docker Bridge Only)
> **Important:** Docker containers (like Airflow) talk to the Ubuntu host over the `172.16.0.0/12` Docker bridge network. Allowing both your **team LAN** and **`172.16.0.0/12`** ensures UFW does **not** block Airflow from uploading to HDFS/Hive.

```bash
# Replace 192.168.1.0/24 with your real LAN subnet (or 10.0.2.0/24 for VirtualBox NAT, or 100.64.0.0/10 for Tailscale)
LAN="192.168.1.0/24"
DOCKER_NET="172.16.0.0/12"

sudo ufw default deny incoming
sudo ufw default allow outgoing

# Always allow SSH first so you don't lock yourself out!
sudo ufw allow from "${LAN}" to any port 22 proto tcp
# (If using NAT mode, also allow SSH from VirtualBox host gateway 10.0.2.2:)
sudo ufw allow from 10.0.2.0/24 to any port 22 proto tcp

for port in 5432 8080 8088 9000 9864 9870 10000 8501; do
    sudo ufw allow from "${LAN}" to any port "${port}" proto tcp
    sudo ufw allow from "${DOCKER_NET}" to any port "${port}" proto tcp
done

sudo ufw --force enable
sudo ufw status numbered
```

### 3.6 Take VirtualBox Snapshot #1: `01-ubuntu-base`
In **VirtualBox** → select `phnom-penh-etl-server` → click the menu icon next to the VM name → **Snapshots** → **Take**:
- **Name:** `01-ubuntu-base`
- **Description:** `Ubuntu Server LTS installed, updated, timezone set, SSH keys & UFW configured.`

---

## Phase 4: Install Docker & Deploy PostgreSQL + Airflow (~10 min)

### 4.1 Install Official Docker Engine + Compose Plugin
```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"
```
**Log out and SSH back in** (`exit`, then `ssh <user>@<VM_IP>`) so Docker works without `sudo`. Verify:
```bash
docker --version
docker compose version
```

### 4.2 Clone the Repository & Prepare Python + `.env`
```bash
mkdir -p ~/projects && cd ~/projects
git clone <YOUR_GITHUB_REPO_URL>
cd phnom-penh-real-estate-etl

# Make sure all shell scripts use LF line endings (safe no-op if already LF)
sed -i 's/\r$//' scripts/*.sh sql/*.sh

# Create Python virtual environment and install dependencies
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt

# Generate strong random .env credentials & Airflow Fernet/Secret keys
python scripts/setup_env.py
```

### 4.3 Start PostgreSQL + Apache Airflow & Sync RBAC Roles
```bash
docker compose up -d --build
```
Wait ~45–60 seconds on first start (while `airflow-init` runs `airflow db migrate` and creates the admin user), then check:
```bash
docker compose ps
```
You should see `pp_realestate_postgres`, `pp_realestate_airflow_webserver`, and `pp_realestate_airflow_scheduler` all **Up (healthy)** (and `airflow-init` exited `0`).

Now sync `etl_writer` and `viz_reader` passwords from `.env` (safe to run anytime):
```bash
python scripts/sync_pg_roles.py
```

---

## Phase 5: Install Hadoop HDFS, YARN & Apache Hive (~15 min)

Our bootstrap script installs **OpenJDK 11** (for Hadoop 3.3.6) + **OpenJDK 8** (pinned for Hive 3.1.3 via `hive-env.sh`), configures passwordless localhost SSH, downloads Hadoop & Hive (with automatic fallback from `downloads.apache.org` to `archive.apache.org`), formats HDFS, starts HDFS/YARN/HiveServer2, and creates `/phnom_penh/bronze`, `/silver`, and `/gold`:

```bash
chmod +x scripts/setup_ubuntu_hadoop_hive.sh scripts/manage_ubuntu_services.sh
./scripts/setup_ubuntu_hadoop_hive.sh
```
*(Wait ~5–10 minutes while it downloads and initializes Hive Metastore.)*

### 5.1 Enable Hadoop & Hive in `.env`
Open `.env` with `nano .env` and update section 6 (replace `192.168.1.50` with your real `hostname -I` IP, and `<your-username>` with your Ubuntu username — e.g., `ubuntu` or `borey`):
```ini
ENABLE_HADOOP_HIVE=true
UBUNTU_SERVER_HOST=192.168.1.50
UBUNTU_SSH_USER=<your-username>
HDFS_NAMENODE_HOST=192.168.1.50
HDFS_USER=<your-username>
YARN_RM_HOST=192.168.1.50
HIVE_HOST=192.168.1.50
HIVE_USER=<your-username>
```
Save (`Ctrl+O`, `Enter`, `Ctrl+X`), then reload Airflow containers so they pick up the new `.env`:
```bash
docker compose up -d airflow-webserver airflow-scheduler
```
> **UFW sanity check:** `setup_ubuntu_hadoop_hive.sh` adds `ufw allow <port>/tcp` if UFW is active. If you want strictly **LAN + Docker-only** access (no `Anywhere` rules), check `sudo ufw status numbered` and delete the extra `Anywhere` rules (highest number first) with `sudo ufw delete <num>`.

### 5.2 Take VirtualBox Snapshot #2: `02-docker-hadoop-ok`
In VirtualBox → **Snapshots** → **Take** → Name: `02-docker-hadoop-ok`.

---

## Phase 6: Verify Everything & Share with the 4 Teammates (~5 min)

### 6.1 Run the Automated 6-Service Connection Check
```bash
source ~/projects/phnom-penh-real-estate-etl/.venv/bin/activate
cd ~/projects/phnom-penh-real-estate-etl
VM_IP="$(hostname -I | awk '{print $1}')"
python scripts/test_ubuntu_connections.py --host "${VM_IP}"
```
Expected result: **`Summary: 6/6 services reachable.`** (SSH, HDFS WebHDFS, YARN, HiveServer2, Airflow webserver/scheduler/metadatabase, PostgreSQL).

### 6.2 Open the 3 Web UIs from Your Windows Browser
*(Use `localhost` instead of `<VM_IP>` if you chose NAT mode.)*
- **Apache Airflow:** `http://<VM_IP>:8080` *(login with `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` from `.env`)*
- **Hadoop NameNode (HDFS):** `http://<VM_IP>:9870`
- **YARN ResourceManager:** `http://<VM_IP>:8088`

### 6.3 Run One Full Verification Test (Pytest + Pipeline + RBAC + Backup)
```bash
# 1. All unit tests pass (69 passed)
python -m pytest -q

# 2. Check HDFS Medallion folders exist
source ~/.bashrc
hdfs dfs -ls -R /phnom_penh

# 3. Verify RBAC: viz_reader MUST be blocked from staging.* (expect "permission denied")
VIZ_PW="$(grep '^VIZ_READER_PASSWORD=' .env | cut -d= -f2-)"
docker exec -e PGPASSWORD="${VIZ_PW}" pp_realestate_postgres \
  psql -U viz_reader -d phnom_penh_realestate -c "SELECT COUNT(*) FROM staging.stg_web_listings;"

# 4. Run one full end-to-end ETL (includes live scrape + HDFS + YARN + Hive + Postgres + DQ + CSV export)
python -m src.load.run_pipeline

# 5. Create first compressed PostgreSQL backup (stored in data/backups/)
python scripts/backup_warehouse.py
```

### 6.4 Take VirtualBox Snapshot #3: `03-demo-ready`
Once everything is green and loaded with fresh live data, take Snapshot #3: **`03-demo-ready`**.

### 6.5 Optional: Install Tailscale for Remote Work from Home
Only needed if teammates cannot sit on the same Wi-Fi:
```bash
curl -fsSL https://tailscale.com/install.sh | sudo sh
sudo tailscale up
tailscale ip -4   # Share this 100.x.y.z IP with teammates on the same Tailscale network
```

### 6.6 What to Share with the Other 4 Teammates (Safely!)
- **Safe to share in team chat:**
  - VM IP address (`<VM_IP>`) and SSH username (`<your-username>`)
  - Web UI URLs (`:8080`, `:9870`, `:8088`, `:8501`)
  - Database name (`phnom_penh_realestate`) and port (`5432`)
- **Share privately (1-on-1 only, NEVER commit to Git or post in public chat):**
  - `viz_reader` username + password (for Power BI / Streamlit / SDA teammates)
  - `etl_writer` / `AIRFLOW_ADMIN_PASSWORD` (only for teammates who need to trigger/debug Airflow)
  - **Never** send `POSTGRES_PASSWORD` (`etl_admin`) or the whole `.env` file unless someone is acting as backup admin.

---

## Phase 7: Everyday Start / Stop & Troubleshooting

### Starting & Stopping Safely (Protects Your Database & HDFS!)
- **Start in background (saves host RAM):** In VirtualBox, click the small arrow next to **Start** → choose **Headless Start** (no big black console window needed; just SSH in from PowerShell).
- **After booting the VM:** Docker containers auto-start (`restart: unless-stopped`). Restart Hadoop & Hive with:
  ```bash
  ./scripts/manage_ubuntu_services.sh start
  ./scripts/manage_ubuntu_services.sh status
  ```
  *(Optional auto-start on boot via `systemd`: see [PERFORMANCE_AND_RELIABILITY.md](./PERFORMANCE_AND_RELIABILITY.md#4-auto-start-on-ubuntu-vm-reboot).)*
- **Always shut down cleanly** *(never click VirtualBox's hard "Power off the machine" unless frozen — it can corrupt HDFS or Derby!)*:
  ```bash
  ./scripts/manage_ubuntu_services.sh stop
  sudo shutdown -h now
  ```

### Common VirtualBox & Ubuntu Problems

| Problem | Cause | Fix |
| :--- | :--- | :--- |
| Only 32-bit OS options or error starting VM | CPU Virtualization (`VT-x`/`AMD-V`) is disabled in BIOS. | Enable it in BIOS/UEFI (see Phase 0.1). |
| Green turtle icon / very slow VM on Windows 11 | Windows Hyper-V / Memory Integrity shares the hypervisor with VirtualBox. | Normal on Windows 11 with Core Isolation; make sure the VM has `4–6` vCPUs (or check Windows Security → Device Security → Core Isolation). |
| `No space left on device` even with 80 GB disk | Ubuntu installer LVM was left checked (only allocated ~half). | Run `sudo lvextend -l +100%FREE /dev/ubuntu-vg/ubuntu-lv && sudo resize2fs /dev/ubuntu-vg/ubuntu-lv`, then check `df -h /`. |
| Bridged Adapter gets no IP or teammates can't ping it | Campus/public Wi-Fi blocks Bridged mode or client-to-client traffic. | Switch to a phone hotspot / router for demo day, use **NAT + Port Forwarding** (Option B), or install **Tailscale** (Phase 6.5). |
| VM IP changed after Wi-Fi/router restart | Router DHCP assigned a new IP. | Check `hostname -I`, update `.env` on the VM (and `docker compose up -d airflow-webserver airflow-scheduler`), and tell teammates. *(Best: set a DHCP reservation for the VM's MAC address in your router.)* |
| Airflow fails to connect to HDFS/Hive (`Connection timed out`) | UFW blocked Docker's bridge network (`172.16.0.0/12`). | Re-run the `DOCKER_NET` UFW loop in Phase 3.5. |
| `HiveServer2` fails `test_ubuntu_connections.py` right after install | Still warming up (takes 20–60s) or wrong Java version. | Wait 30s and retry; inspect `tail -n 50 ~/hiveserver2.log` and confirm `/opt/hive/conf/hive-env.sh` uses `java-8-openjdk`. |
| `permission denied` on `docker compose` | User wasn't re-logged after `usermod -aG docker`. | Run `exit` and SSH back in. |
