# Automatic_DockerVM / dvm CLI

Ein modernes Python-basiertes CLI-Tool zur Verwaltung Ihrer Docker-VM, das die alten Shell-Skripte ersetzt.

## Features

*   **System Updates**: Automatische (unattended-upgrades) und manuelle Updates inkl. E-Mail-Benachrichtigungen.
*   **Container Management**: Installation von Dockhand, Lazydocker, Container-Templates (z.B. Unifi) und DNS-Server (AdGuard).
*   **Netzwerk**: Konfiguration von Statischen IPs (Netplan), IPVLANs und Netbird VPN Client.
*   **GPU Management**: Automatische Treiber-Installation, Docker-GPU-Setup, Persistence Mode, Update-Sperren (Hold) sowie `amdgpu_top` (AMD GPU Monitor) Installation und Live-Anzeige.
*   **Laufwerke (Disk)**: Einbinden von Festplatten/Netzlaufwerken (ext4, CIFS/SMB, NFS), Speicher erweitern (growpart) und Docker-Speicherort verschieben.
*   **Sicherheit**: Integrierte Update-Blacklist zum Schutz von NVIDIA-Treibern oder eigenen Systemkomponenten.

## Installation

```bash
apt install git -y
git clone https://github.com/D4rk-Sh4dw/Automatic_DockerVM.git
cd Automatic_DockerVM
chmod +x setup.sh
./setup.sh
```

## Nutzung

### Interaktives Menü

Starten Sie einfach `dvm` ohne Argumente:

```bash
dvm
```

Es öffnet sich ein **zweistufiges Auswahlmenü** mit Kategorien und Beschreibungstexten zu jedem Befehl:

1. **Kategorie wählen** – z.B. `System Management`, `Installation`, `Netzwerk`, `GPU`, `Laufwerke`, `Sonstiges`.
2. **Befehl wählen** – jeder Eintrag zeigt neben dem Namen einen kurzen Beschreibungstext, was der Befehl macht.

Navigation:

*   Pfeiltasten `↑` / `↓` zum Auswählen, `Enter` zum Bestätigen.
*   `← Zurück zur Kategorieauswahl` bringt Sie eine Ebene hoch.
*   `Beenden` oder `Ctrl+C` schließt das Menü.
*   Nach Ausführung eines Befehls kehren Sie mit `Enter` ins Untermenü der Kategorie zurück.

### Direkte Befehle

Alle Befehle sind auch direkt aufrufbar (praktisch für Skripte / Cron):

```bash
dvm --help                  # Übersicht aller Kategorien
dvm commands                # Tabellenübersicht aller Befehle mit Beschreibung
dvm update system           # Beispiel: manuelles System-Update
dvm install dockhand        # Beispiel: Dockhand installieren
dvm disk mount              # Beispiel: neue Festplatte einbinden
```

Eine ausführliche Erklärung aller Befehle findet ihr hier:
https://github.com/D4rk-Sh4dw/Automatic_DockerVM/blob/main/COMMANDS_DE.md

## Shell-Aliase

`setup.sh` trägt beim Installieren einen kleinen Block (`# >>> dvm aliases >>>`)
systemweit in `/etc/bash.bashrc` und – falls `/etc/zsh` existiert –
`/etc/zsh/zshrc` ein. Der Block sourct `shell/dvm_aliases.sh` aus dem Git-Repo
(Pfad über `/etc/dvm/repo_path`), deshalb bringt `dvm update self` die Aliase
automatisch mit auf den neuesten Stand – eine neue Shell genügt. Laufende
interaktive Shells bemerken die geänderte Datei selbst und laden die Aliase beim
nächsten Prompt automatisch neu (Hinweis „dvm: Aliase aktualisiert“). Beim
manuellen `dvm update self` im Terminal darf `dvm shell aliases` ggf. nach dem
sudo-Passwort fragen; in Cron läuft es ohne TTY still weiter. Dadurch sind
die Aliase auch in einer root-Shell verfügbar. Ohne Root-/sudo-Rechte wird der
Block ersatzweise nur in `~/.bashrc` und – falls vorhanden – `~/.zshrc` des
aufrufenden Benutzers eingetragen.

Verfügbar sind u.a. `dcd` / `dcu` / `dcud` / `dcupdate` (Docker Compose), `dps` /
`dpsa` / `dimg` / `dst` / `dprune` (Docker), `hs` (History durchsuchen), `ds`
(`docker ps` filtern), `dl` (Logs), `dex` (Shell im Container), `dip` (IP),
`dcdir` (in das Compose-Verzeichnis wechseln), `dpsi` (`dvm ps`) und `dvmu`
(`dvm update self`). Eine Übersicht zeigt `dhelp` bzw. `dvm shell aliases-list`.

*   Eigene Aliase gehören in `~/.dvm_aliases.local` (wird am Ende geladen und von
    dvm nie überschrieben).
*   Einzelne Nutzer können die Aliase abschalten: `export DVM_NO_ALIASES=1` vor
    dem Block (z.B. am Anfang von `~/.bashrc`).
*   Entfernen: `dvm shell aliases-remove` (entfernt den Block systemweit und aus
    den Benutzer-rc-Dateien und setzt `/etc/dvm/aliases_disabled` sowie
    `~/.config/dvm/aliases_disabled`, damit der Block nicht automatisch
    wiederkehrt). Wieder aktivieren: `dvm shell aliases`.
*   Aktivieren ohne neue Shell: `source /etc/bash.bashrc` bzw.
    `source /etc/zsh/zshrc`.
*   Hinweis: `cc` ist nur in interaktiven Shells ein Alias für `clear` und
    überdeckt dort einen eventuell vorhandenen C-Compiler-Alias.

## Container-Browser (`dvm ps`)

```bash
dvm ps            # alle Container, interaktiv
dvm ps strom      # nur Treffer (Name, Image, Compose-Projekt)
dvm ps -a --all   # Standard: auch gestoppte Container
```

Zeigt eine Tabelle mit Status, Image, CPU/RAM, Ports sowie Compose-Projekt und
-pfad. Nach der Auswahl eines Containers gibt es eine Detailansicht (Status,
Netzwerke, Mounts, Compose-Infos, letzte Logzeilen) und ein Aktionsmenü: Logs
(statisch/live), Shell, Start/Stop/Restart, Compose-Aktionen (pull + up -d,
force-recreate, down), Compose-Datei ansehen/bearbeiten, Inspect-JSON.

## Fehlerbehebung (Troubleshooting)

### Befehle fehlen (z.B. nach einem Update)
Falls nach einem `dvm update self` neue Befehle (wie z.B. `dvm disk`) immer noch fehlen sollten, liegt das in der Regel an einem Konflikt der lokalen Version mit GitHub. Dies kann durch einen manuellen Reset behoben werden.

Gehe dazu in das Verzeichnis, in das du `dvm` geklont/installiert hast (z.B. `/mnt/dvm/Automatic_DockerVM`), und führe folgendes aus:

```bash
cd /DEIN/INSTALLATIONS/PFAD
git fetch origin
git reset --hard origin/main
dvm update self
```
Dadurch wird dein lokales Repository hart auf den aktuellen Stand von GitHub gesetzt und alle Befehle sollten wieder funktionieren.

## FAQ

### Was ist der Unterschied zwischen `dvm gpu toggle-hold` und `dvm update blacklist`?

Beide Befehle können Pakete vor Updates schützen (per `apt-mark hold`), haben aber unterschiedliche Einsatzgebiete:

*   **`dvm update blacklist` (Der intelligente Schutz)**: Dies ist dein flexibles Sicherheitsnetz für System-Updates. Du definierst hier Muster (wie z.B. für Docker, NVIDIA oder eigene Dienste). Automatische Hintergrund-Updates (`unattended-upgrades`) ignorieren diese Pakete komplett. Wenn du das System manuell über `dvm update system` aktualisierst, wird die Blacklist ausgelesen und du wirst *interaktiv* gefragt, ob du den Schutz für dieses Update ausnahmsweise aufheben möchtest.
*   **`dvm gpu toggle-hold` (Die manuelle Handbremse)**: Ein direkter Ein-/Ausschalter, der *ausschließlich* für NVIDIA- und CUDA-Treiber zuständig ist. Er schreibt keine Config-Dateien, sondern setzt einfach sofort den harten Sperr-Status im direkten System. Er fragt beim Update nicht dynamisch nach. Sehr nützlich, wenn du bei Treiberarbeiten die GPU mal eben schnell manuell festsetzen oder befreien willst.
