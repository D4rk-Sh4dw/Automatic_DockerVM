# DockerVM CLI - Befehlsreferenz

Diese Dokumentation beschreibt alle verfügbaren Befehle des `dvm` (DockerVM Management) CLI-Tools im Detail.

## 🔄 System Management (`dvm update`)

Diese Befehle dienen der Wartung und Aktualisierung des Host-Systems und der installierten Dienste.

### `dvm update system`
Führt ein manuelles System-Update durch.
- **Was passiert:**
  1. Validiert `sudo` Rechte.
  2. Prüft auf geblockte Pakete (Blacklist) aus der `unattended-upgrades` Konfiguration.
  3. Führt `apt clean` und `apt autoremove` durch, um Speicherplatz freizugeben.
  4. Führt `apt update` (Paketlisten aktualisieren) und `apt upgrade` (Pakete aktualisieren) durch.
- **Besonderheiten:** Wenn Pakete auf der Blacklist stehen (z.B. Nvidia-Treiber), werden diese vor dem Update auf "hold" gesetzt, um versehentliche Aktualisierungen zu verhindern, und danach wieder freigegeben (sofern nicht anders gewünscht).

### `dvm update auto`
Aktiviert und konfiguriert automatische Sicherheitsupdates (`unattended-upgrades`).
- **Was passiert:**
  1. Fragt ab, welche kritischen Pakete (Nvidia, CUDA, Docker) von automatischen Updates ausgeschlossen werden sollen (Blacklist).
  2. Erstellt/Aktualisiert `/etc/apt/apt.conf.d/20auto-upgrades` und `/etc/apt/apt.conf.d/51unattended-upgrades-blacklist`.
  3. Installiert und aktiviert den `unattended-upgrades` Dienst.
- **Warum:** Wichtig für die Sicherheit, ohne dabei kritische Treiber (wie GPU) automatisch zu zerschießen.

### `dvm update blacklist`
Konfiguriert gezielt Ausnahmen (Blacklist) für System-Updates, ohne Auto-Updates konfigurieren zu müssen.
- **Was passiert:**
  1. Liest bestehende Ausnahmen aus, lässt dich dann reguläre Pakete (wie Nvidia-Treiber oder Docker) auswählen oder manuell suchen. Existierende Einträge können so auch wieder entfernt werden.
  2. Speichert diese in der Datei `/etc/apt/apt.conf.d/51unattended-upgrades-blacklist`.
- **Warum:** Nützlich, wenn du `dvm update system` verwenden willst, aber automatische Updates per `dvm update auto` (unattended-upgrades) nicht einschaltest. Die Blacklist wird von `dvm update system` trotzdem respektiert, um Pakete auf "hold" zu setzen.

### `dvm update mail`
Konfiguriert E-Mail-Benachrichtigungen für System-Events (z.B. fehlgeschlagene Updates).
- **Was passiert:**
  1. Installiert `msmtp` (SMTP-Client) und `bsd-mailx`.
  2. Fragt interaktiv nach SMTP-Server-Daten (Host, Port, User, Passwort).
  3. Erstellt die Konfiguration unter `/etc/msmtprc` und verlinkt `sendmail` auf `msmtp`.
  4. Konfiguriert apt so, dass E-Mails bei Updates (oder nur bei Fehlern) gesendet werden.
  5. Sendet optional eine Test-E-Mail.

### `dvm update cron`
Richtet automatische Updates für das CLI-Tool selbst ein.
- **Was passiert:**
  1. Erstellt einen Cron-Job (`crontab`), der regelmäßig `dvm update self` ausführt.
  2. Intervalle: Täglich (04:00 Uhr) oder Wöchentlich (Sonntags 04:00 Uhr).
  3. Logs werden nach `~/dvm_update.log` oder `/var/log/dvm_update.log` geschrieben.

### `dvm update dockhand`
Aktualisiert den Dockhand-Container.
- **Was passiert:**
  1. Wechselt in das Dockhand-Verzeichnis.
  2. Führt `docker-compose pull` (Images aktualisieren) und `docker-compose up -d` (Neustart) aus.

### `dvm update compose`
Richtet einen Cronjob für automatische Docker Compose Updates eines beliebigen Stacks ein.
- **Was passiert:**
  1. Sucht Unterordner unter `DVM_BASE_PATH` (Standard `/mnt/volumes`) nach `docker-compose.yml` und bietet sie zur Auswahl an. Alternativ kann ein eigener absoluter Pfad angegeben werden.
  2. Fragt den gewünschten Zeitplan ab (Täglich / Wöchentlich / Monatlich mit Stunde+Minute, oder eigener Cron-Ausdruck `M H DoM Mon DoW`).
  3. Installiert bzw. aktualisiert das Helfer-Skript `/usr/local/bin/dvm-update-compose.sh` (idempotent — wird bei jedem Aufruf neu geschrieben). Das Skript führt bei Ausführung `docker compose pull`, `docker compose up -d --remove-orphans` und `docker image prune -f` aus und loggt nach `/var/log/dvm_compose_update.log` (root) bzw. `~/dvm_compose_update.log` (User).
  4. Fügt einen Eintrag in die User-Crontab ein (`SCHEDULE /usr/local/bin/dvm-update-compose.sh "PFAD"`). Existiert bereits ein Eintrag für denselben Compose-Pfad, wird er nach Rückfrage ersetzt.
- **Hinweis:** Das Helfer-Skript erkennt zur Laufzeit selbst, ob `docker compose` (V2) oder `docker-compose` (V1) verfügbar ist.

### `dvm update compose-list`
Zeigt alle dvm-verwalteten Compose-Update-Cronjobs an und bietet interaktive Verwaltung.
- **Was passiert:**
  1. Liest die User-Crontab und filtert alle Einträge, die `/usr/local/bin/dvm-update-compose.sh` aufrufen.
  2. Zeigt sie tabellarisch (Zeitplan + Compose-Datei) an.
  3. Bietet Aktionen: `Nichts ändern`, `Zeitplan eines Eintrags ändern`, `Eintrag entfernen`, `Alle Einträge entfernen`.
  4. Bei einer Änderung wird die Crontab entsprechend neu geschrieben.

### `dvm update self`
Aktualisiert das `dvm` CLI-Tool.
- **Was passiert:**
  1. Geht in das Git-Repository des Tools.
  2. Führt `git pull` aus.
  3. Installiert das Tool neu via `uv pip install --reinstall .`.

---

## 📥 Installation (`dvm install`)

Installiert Anwendungen, Dienste und Tools.

### `dvm install docker`
Installiert die Docker Engine.
- **Was passiert:**
  1. Fügt das offizielle Docker-Repository hinzu.
  2. Installiert `docker-ce`, `docker-ce-cli`, `containerd.io` und Plugins.
  3. Fügt den aktuellen Benutzer zur `docker` Gruppe hinzu.

### `dvm install dockhand`
Installiert Dockhand (Portainer-Alternative) mit PostgreSQL.
- **Was passiert:**
  1. Fragt Datenbank-Zugangsdaten ab.
  2. Erstellt ein Installationsverzeichnis und eine `docker-compose.yml`.
  3. Startet die Container.

### `dvm install lazydocker`
Installiert Lazydocker, ein Terminal-UI für Docker.
- **Was passiert:**
  1. Lädt das offizielle Installationsskript und führt es aus.
  2. Installiert das Binary nach `/usr/local/bin`.

### `dvm install gdu`
Installiert gdu (Go Disk Usage Analyzer).
- **Was passiert:**
  1. Führt `apt update` aus.
  2. Installiert `gdu` über den Paketmanager.

### `dvm install netbird`
Installiert den Netbird VPN Client.
- **Was passiert:**
  1. Lädt das offizielle Installationsskript und führt es aus.
  2. Fragt interaktiv nach einem Setup Key.
  3. Verbindet den Client via `netbird up` (entweder mit Setup Key oder für manuellen Login).

### `dvm install zsh`
Richtet eine moderne Shell-Umgebung ein.
- **Was passiert:**
  1. Installiert `zsh`, `git`, `curl` und Schriften.
  2. Installiert **Oh My Zsh**.
  3. Klont Plugins (`zsh-autosuggestions`, `zsh-syntax-highlighting`) und aktiviert sie in der `.zshrc`.
  4. Ändert auf Wunsch die Standard-Shell des Benutzers.

### `dvm install container`
Installiert einen Docker-Container basierend auf einem Template.
- **Was passiert:**
  1. Listet verfügbare Templates aus dem `templates/` Ordner auf.
  2. Liest die `.env` des Templates und fragt die Werte interaktiv ab.
  3. Erstellt das Zielverzeichnis, kopiert `docker-compose.yml` und generiert die `.env`.
  4. Startet den Container.

### `dvm install dns-server`
Installiert einen DNS-Server Stack (AdGuard Home).
- **Was passiert:**
  1. Deaktiviert `systemd-resolved`, um Port 53 freizugeben (setzt stattdessen Cloudflare/Google DNS im Host).
  2. Lädt `docker-compose.yml` und Configs von GitHub.
  3. Startet den Stack.

---

## 🌐 Netzwerk (`dvm network`)

Tools zur Konfiguration von Host- und Docker-Netzwerken.

### `dvm network ip`
Konfiguriert eine statische IP-Adresse für den Host (Ubuntu/Debian via Netplan).
- **Was passiert:**
  1. Fragt IP, Gateway und DNS-Server ab.
  2. Erstellt ein Backup der aktuellen Netplan-Config in `/etc/netplan/backup/`.
  3. Schreibt eine neue Konfiguration (`01-netcfg.yaml`) und wendet sie mit `netplan apply` an.
  4. Bei Fehler wird das Backup automatisch wiederhergestellt.

### `dvm network ipvlan`
Erstellt ein Docker-Netzwerk mit dem `ipvlan` Treiber.
- **Was passiert:**
  1. Fragt Subnetz, Gateway, IP-Range und Parent-Interface ab.
  2. Führt `docker network create -d ipvlan ...` aus.

### `dvm network create`
Erstellt ein beliebiges Docker-Netzwerk.
- **Was passiert:**
  1. Erlaubt Auswahl eines vordefinierten Namens oder Eingabe eines eigenen.
  2. Wählt den Treiber (`bridge`, `overlay`, `macvlan`).
  3. Führt `docker network create` aus.

### `dvm network list`
- **Was passiert:** Zeigt alle Docker-Netzwerke tabellarisch an (`docker network ls`).

---

## 🎮 GPU (`dvm gpu`)

Verwaltung von NVIDIA Grafikkarten für Passthrough und Docker.

### `dvm gpu check`
- **Was passiert:** Prüft mittels `lspci`, ob eine NVIDIA GPU am PCI-Bus erkannt wird.

### `dvm gpu install-driver`
Installiert den NVIDIA-Treiber.
- **Was passiert:**
  1. Lädt wichtige Build-Tools (`build-essential`).
  2. Lädt den Treiber-Runfile herunter (URL kann angegeben werden, sonst Default).
  3. Führt die Installation mit DKMS-Support durch (damit Kernel-Updates den Treiber nicht brechen).
  4. Installiert `nvtop` zur Überwachung.

### `dvm gpu setup-docker`
Macht die GPU in Docker verfügbar.
- **Was passiert:**
  1. Installiert das Import `nvidia-container-toolkit`.
  2. Konfiguriert die Docker Runtime (`nvidia-ctk runtime configure`).
  3. Startet Docker neu und führt einen Test-Container (`nvidia-smi` im Container) aus.

### `dvm gpu setup-persistence`
Aktiviert den Persistence Mode (verhindert, dass der Treiber entladen wird, wenn keine Anwendung läuft).
- **Was passiert:** Erstellt einen Cron-Job (`@reboot`), der `nvidia-smi -pm 1` beim Start ausführt.

### `dvm gpu toggle-hold`
Sperrt oder entsperrt manuelle Updates für NVIDIA- und CUDA-Treiberpakete.
- **Was passiert:**
  1. Sucht nach NVIDIA- und CUDA-Paketen auf dem System.
  2. Setzt den Status der Pakete über `apt-mark` auf "hold" (gesperrt) oder "unhold" (entsperrt).
- **Warum:** Nützlich als direkte Handbremse, um bei Treiberarbeiten Updates manuell zu blockieren. Im Gegensatz zur Blacklist greift dies direkt bei allen manuellen `apt` Aufrufen.

### `dvm gpu amd-install`
Installiert oder aktualisiert `amdgpu_top` (AMD GPU Monitor) aus dem offiziellen GitHub-Release.
- **Optionen:**
  - `--gui` — installiert die Variante mit GUI (zieht zusätzliche GUI-Bibliotheken nach). Standard ist die Variante ohne GUI für Server.
  - `--force` — installiert auch dann neu, wenn die erkannte Version bereits aktuell ist.
- **Was passiert:**
  1. Prüft per `lspci`, ob eine AMD GPU vorhanden ist (sonst wird nachgefragt).
  2. Fragt das neueste Release über die GitHub API ab (Architektur wird automatisch erkannt: `amd64`/`arm64`).
  3. Lädt das passende `.deb`-Paket herunter, prüft – falls von GitHub geliefert – die SHA256-Prüfsumme und installiert es via `apt` (Abhängigkeiten werden automatisch aufgelöst).
- **Update:** Einfach `dvm gpu amd-install` erneut ausführen.

### `dvm gpu amd-top`
Startet `amdgpu_top` (TUI) zur Überwachung der AMD GPU (Auslastung, VRAM, Temperatur, Prozesse).
- **Optionen:**
  - `--smi` — einfache Übersicht im Stil von `nvidia-smi`.
- **Was passiert:** Ist `amdgpu_top` nicht installiert, wird die Installation angeboten. Anschließend wird die TUI gestartet (Beenden mit `q`). Benötigen einzelne Werte Root-Rechte, hilft `sudo amdgpu_top`.

### `dvm gpu amd-uninstall`
Entfernt `amdgpu_top` (`sudo apt remove -y amdgpu-top`) nach einer Rückfrage. Ist das Paket nicht installiert, wird nur ein Hinweis ausgegeben.

---

## 💾 Laufwerke (`dvm disk`)

Verwaltung von virtuellen Festplatten (vdisks) und Laufwerken.

### `dvm disk mount`
Formatiert eine neue, unbenutzte Festplatte und bindet sie dauerhaft ins System ein.
- **Was passiert:**
  1. Sucht nach nicht-eingebundenen Festplatten (`lsblk`) und fragt, welche formatiert werden soll.
  2. Bietet eine Auswahl des gewünschten Dateisystems an (`ext4`, `xfs`, `btrfs`).
  3. Formatiert die gewählte Festplatte mit dem gewählten Dateisystem (Achtung: Datenverlust!).
  4. Fragt den gewünschten Mountpoint ab (z.B. `/mnt/data`).
  5. Ermittelt die UUID der Festplatte und trägt sie zusammen mit dem Mountpoint in die `/etc/fstab` ein.
  6. Bindet die Festplatte im Laufenden Betrieb über `mount -a` ein und setzt Berechtigungen für den aktuellen Benutzer.

### `dvm disk mount-cifs`
Bindet ein CIFS/SMB Netzlaufwerk interaktiv ein.
- **Was passiert:**
  1. Fragt Netzwerkpfad, lokalen Mountpoint, Benutzername und Passwort ab.
  2. Installiert ggf. `cifs-utils`.
  3. Speichert die Anmeldedaten sicher unter `/etc/dvm-credentials/`.
  4. Trägt das Netzlaufwerk mit den Optionen `x-systemd.automount,_netdev,nofail` in die `/etc/fstab` ein.
     - `x-systemd.automount`: Das Laufwerk wird erst bei tatsächlichem Zugriff verbunden (spart Ressourcen, verhindert Hänger beim Booten).
     - `_netdev`: Stellt sicher, dass das Netzwerk verfügbar ist, bevor der Mount-Versuch unternommen wird.
     - `nofail`: Verhindert, dass der Bootvorgang abbricht, falls das Laufwerk mal nicht erreichbar sein sollte.
  5. Wendet den neuen Eintrag sofort mit `mount -a` an.

### `dvm disk mount-nfs`
Bindet ein NFS Netzlaufwerk interaktiv ein.
- **Was passiert:**
  1. Fragt Netzwerkpfad und lokalen Mountpoint ab.
  2. Installiert ggf. `nfs-common`.
  3. Trägt das Netzlaufwerk mit den Optionen `x-systemd.automount,_netdev,nofail` in die `/etc/fstab` ein.
     - `x-systemd.automount`: Das Laufwerk wird erst bei tatsächlichem Zugriff verbunden (spart Ressourcen, verhindert Hänger beim Booten).
     - `_netdev`: Stellt sicher, dass das Netzwerk verfügbar ist, bevor der Mount-Versuch unternommen wird.
     - `nofail`: Verhindert, dass der Bootvorgang abbricht, falls das Laufwerk mal nicht erreichbar sein sollte.
  4. Wendet den neuen Eintrag sofort mit `mount -a` an.

### `dvm disk expand`
Interaktive Möglichkeit, Speicher von Festplatten (vdisks/vhdx) zu erweitern, nachdem diese z.B. im Hypervisor vergrößert wurden.
- **Was passiert:**
  1. Sucht nach eingebundenen Partitionen (`lsblk`), die potenziell erweitert werden können.
  2. Bietet eine interaktive Auswahl der zu vergrößernden Partition an.
  3. Installiert bei Bedarf das Paket `cloud-guest-utils` für das Tool `growpart`.
  4. Führt `growpart` aus, um die Partition auf den maximal verfügbaren Speicherplatz auf der physischen Festplatte auszudehnen.
  5. Führt anschließend (je nach Dateisystem: ext2/3/4, xfs, btrfs) das passende Tool zur Dateisystem-Vergrößerung (z.B. `resize2fs` oder `xfs_growfs`) aus, damit das Betriebssystem den neuen Platz auch nutzen kann.

### `dvm disk remount`
Repariert defekte Mounts in der `/etc/fstab`, z.B. wenn sich die UUID einer virtuellen Festplatte nach einer Änderung im Hypervisor geändert hat.
- **Was passiert:**
  1. Sucht nach fehlenden UUIDs in der `/etc/fstab`.
  2. Bietet unvergebene, formatierte Laufwerke an, um den Platz der fehlenden UUID einzunehmen.
  3. Aktualisiert `/etc/fstab` und wendet die Mounts sofort an (`mount -a`).

### `dvm disk docker-storage`
Ändert den Speicherort der Docker-Daten **inklusive containerd root**.
- **Was passiert:**
  1. Stoppt `docker`, `docker.socket` und `containerd`.
  2. Kopiert bestehende Docker-Daten (`data-root`) **und** containerd-Daten (`root`) per `rsync` an den neuen Speicherort.
  3. Passt `/etc/docker/daemon.json` (`data-root`) sowie `/etc/containerd/config.toml` (`root` und `state`) an.
  4. Optional wird ein systemd-Override mit `RequiresMountsFor=<neuer-pfad>` für Docker und containerd erstellt.
  5. Startet die Dienste neu und führt Verifikationen aus (Runtime-Root, Overlay-Mounts, Altpfad-Größe).
  6. Erst danach können alte Pfade als Backup behalten oder gelöscht werden.

### `dvm disk docker-clean-backup`
Löscht das alte Backup des Docker-Speicherorts, nachdem dieser mit `dvm disk docker-storage` verschoben wurde.
- **Was passiert:**
  1. Prüft, ob ein Backup des alten Speicherorts (z.B. `/var/lib/docker.bak`) existiert.
  2. Fragt nach Bestätigung und löscht das alte Backup, um Speicherplatz freizugeben.

### `dvm disk usage`
Analysiert den Speicherplatzverbrauch interaktiv mit dem Tool `gdu`.
- **Was passiert:**
  1. Prüft, ob `gdu` installiert ist, und installiert es gegebenenfalls über `apt-get` nach.
  2. Startet die interaktive Benutzeroberfläche von `gdu` auf dem Wurzelverzeichnis `/`, um große Dateien und Verzeichnisse aufzuspüren.

### `dvm disk docker-prune-cron`
Richtet einen automatischen Cronjob zur regelmäßigen Bereinigung von Docker (image prune) ein.
- **Was passiert:**
  1. Fragt interaktiv nach dem gewünschten Intervall (Täglich um 03:00 Uhr, Wöchentlich oder Deaktivieren).
  2. Fügt einen neuen Eintrag zum Crontab des Benutzers hinzu: `docker image prune -a -f`, wobei die Ausgaben in eine Log-Datei geschrieben werden.
  3. Entfernt alte Einträge bei einer Deaktivierung.

---

## 🐳 Container (`dvm ps`)

### `dvm ps [term]`
Interaktiver Container-Browser (optional mit Suchbegriff).
- **Was passiert:**
  1. Liest alle Container (`docker ps -a --format '{{json .}}'`), ergänzt Details per `docker inspect` und für laufende Container `docker stats --no-stream`.
  2. Filtert – falls `term` angegeben – case-insensitiv nach Name, Image und Compose-Projekt und zeigt eine Tabelle (#, Name, Status, Image, CPU %, RAM, Ports, Compose-Projekt, Compose-Pfad).
  3. Bei genau einem Treffer direkt die Detailansicht, sonst Auswahl per Menü.
- **Detailansicht:** ID, Image, Status, Startzeit/Uptime, Restart-Anzahl, Health, Restart-Policy, Ports, Netzwerke inkl. IP, Mounts, Compose-Projekt/-Verzeichnis/-Datei/-Service, CPU/RAM/NET I/O/BLOCK I/O sowie die letzten 15 Logzeilen.
- **Aktionen:** Logs (letzte 200 Zeilen bzw. live), Shell im Container (bash, sonst sh), Neustarten, Stoppen, Starten, Compose-Stack aktualisieren (`pull` + `up -d`), neu erstellen (`up -d --force-recreate`), stoppen (`down`), `docker-compose.yml` anzeigen (YAML) oder bearbeiten (`$EDITOR` bzw. nano), Hinweis für `cd <Compose-Verzeichnis>`, Inspect-JSON.
- **Hinweis:** `--all/-a` ist standardmäßig aktiv (auch gestoppte Container). Docker wird ohne `sudo` verwendet, falls der Benutzer es darf, sonst mit `sudo docker`.

---

## 🐚 Shell-Aliase (`dvm shell`)

Die Aliase selbst liegen in `shell/dvm_aliases.sh` im Git-Repo. Der Block (`# >>> dvm aliases >>>`) steht **systemweit** in `/etc/bash.bashrc` und – falls `/etc/zsh` existiert – `/etc/zsh/zshrc` und bindet die Datei über `/etc/dvm/repo_path` ein. Dadurch sind die Aliase für alle Nutzer (auch root) verfügbar und `dvm update self` sorgt automatisch für aktuelle Aliase; laufende interaktive Shells laden die Datei bei geänderter mtime beim nächsten Prompt selbst neu. Ohne Root-/sudo-Rechte wird der Block ersatzweise in `~/.bashrc` und (falls vorhanden) `~/.zshrc` des aufrufenden Benutzers eingetragen. Eigene Aliase gehören in `~/.dvm_aliases.local`. Einzelne Nutzer können die Aliase mit `export DVM_NO_ALIASES=1` vor dem Block (z.B. am Anfang von `~/.bashrc`) abschalten.

### `dvm shell aliases`
Installiert bzw. aktualisiert den systemweiten Alias-Block (Option `--quiet` für Cron/Skripte, nutzt dann `sudo -n`). Ohne `--quiet` (interaktiver Aufruf mit TTY, z.B. durch `dvm update self` im Terminal) darf ggf. nach dem sudo-Passwort gefragt werden; `dvm update self` setzt `--quiet` nur ohne TTY (Cron).
- **Was passiert:**
  1. Schreibt den Block nach `/etc/bash.bashrc` und – falls `/etc/zsh` existiert – nach `/etc/zsh/zshrc` (Datei wird bei Bedarf angelegt). Als normaler Nutzer wird dafür `sudo` verwendet und ggf. nach dem Passwort gefragt; mit `--quiet` wird `sudo -n` genutzt und bei fehlenden Rechten auf die Benutzer-rc-Dateien ausgewichen.
  2. Ersetzt einen vorhandenen Block in-place (Formatänderungen kommen so an), sonst wird er angehängt.
  3. Löscht gesetzte Opt-out-Marker `/etc/dvm/aliases_disabled` und `~/.config/dvm/aliases_disabled`.
- **Fallback ohne Root-/sudo-Rechte:** Block nur in `~/.bashrc` (immer) und `~/.zshrc` (nur wenn vorhanden bzw. zsh installiert); es erscheint ein Hinweis.
- **Aktivieren:** `source /etc/bash.bashrc` bzw. `source /etc/zsh/zshrc` oder neue Shell öffnen.

### `dvm shell aliases-remove`
Entfernt den Block systemweit (aus `/etc/bash.bashrc`/`/etc/zsh/zshrc`) und aus `~/.bashrc`/`~/.zshrc` und setzt `/etc/dvm/aliases_disabled` sowie `~/.config/dvm/aliases_disabled`, damit `dvm` ihn nicht automatisch wieder einträgt. Für die systemweiten Dateien wird ggf. nach dem sudo-Passwort gefragt.

### `dvm shell aliases-list`
Zeigt eine Tabelle aller Aliase und Funktionen (Gruppe, Name, Befehl, Beschreibung). Die Liste wird aus den `#@`-Metadatenzeilen in `shell/dvm_aliases.sh` erzeugt; im Shell-Block selbst zeigt `dhelp` dieselben Zeilen gruppiert an.

### Alias-Tabelle

| Name | Befehl | Beschreibung |
| --- | --- | --- |
| `dcd` | `docker compose down` | Compose-Stack stoppen |
| `dcu` | `docker compose up` | Compose-Stack starten |
| `dcud` | `docker compose up -d` | Compose-Stack im Hintergrund starten |
| `dcr` | `docker compose restart` | Compose-Stack neu starten |
| `dcp` | `docker compose pull` | Compose-Images aktualisieren |
| `dcps` | `docker compose ps` | Compose-Container anzeigen |
| `dcl` | `docker compose logs -f --tail=100` | Compose-Logs live verfolgen |
| `dcupdate` | `docker compose pull && docker compose up -d --remove-orphans` | Compose-Stack aktualisieren |
| `dps` | `docker ps` | Laufende Container anzeigen |
| `dpsa` | `docker ps -a` | Alle Container anzeigen |
| `dimg` | `docker images` | Images anzeigen |
| `dst` | `docker stats --no-stream` | Ressourcenverbrauch (einmalig) |
| `dprune` | `docker system prune` | Ungenutzte Docker-Daten entfernen |
| `dl <container>` | `docker logs -f --tail 200` | Logs eines Containers verfolgen |
| `dex <container> [cmd]` | `docker exec -it` | Shell/Befehl im Container ausführen |
| `dip <container>` | `docker inspect` (IPs) | IP-Adressen eines Containers |
| `dcdir <container>` | `cd <compose working_dir>` | In das Compose-Verzeichnis wechseln |
| `hs [begriff ...]` | `history | grep -i` (zsh: `fc -l 1`) | Shell-History durchsuchen |
| `ds [begriff]` | `docker ps | awk` | `docker ps` nach Begriff filtern (Kopfzeile bleibt) |
| `dpsi` | `dvm ps` | Interaktiver Container-Browser |
| `dvmu` | `dvm update self` | dvm selbst aktualisieren |
| `cc` | `clear` | Bildschirm leeren (nur interaktiv) |
| `dhelp` | `dhelp` | Übersicht aller Aliase anzeigen |

---

## ℹ️ Sonstiges

### `dvm commands`
Zeigt eine Übersicht aller Befehle direkt im Terminal an.
