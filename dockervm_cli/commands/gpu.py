import typer
import subprocess
import os
import sys
import shlex
import shutil
import json
import re
import hashlib
import tempfile
import urllib.request
import urllib.error
import questionary
from typing import Optional
from dockervm_cli.utils import print_status, print_error, print_success, run_command

app = typer.Typer(help="Verwaltung der GPU Einstellungen (NVIDIA & AMD).")

@app.command("check")
def check():
    """Prüft, ob die VM die NVIDIA GPU sieht."""
    print_status("Prüfe auf NVIDIA GPU...", nl=False)
    try:
        # lspci | grep -i nvidia
        result = subprocess.run("lspci | grep -i nvidia", shell=True, capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip():
            print_success(" NVIDIA GPU erkannt!")
            print(result.stdout)
        else:
            print_error(" Keine NVIDIA GPU erkannt.")
            print("Bitte Proxmox VM Konfiguration prüfen.")
            raise typer.Exit(code=1)
    except Exception as e:
        print_error(f" Fehler beim Prüfen der GPU: {e}")
        raise typer.Exit(code=1)

@app.command("install-driver")
def install_driver(url: Optional[str] = typer.Option(None, help="Benutzerdefinierte URL für den Treiber-Download")):
    """Installiert NVIDIA Treiber und Abhängigkeiten."""
    
    default_url = "https://uk.download.nvidia.com/XFree86/Linux-x86_64/580.119.02/NVIDIA-Linux-x86_64-580.119.02.run"

    if url is None:
        # Interaktive Abfrage mit Default-Wert
        url = questionary.text(
            "Bitte NVIDIA Treiber Download-Link eingeben:",
            default=default_url
        ).ask()
        
    if not url:
        print_error("Keine URL angegeben.")
        raise typer.Exit(code=1)

    print_status("Installiere Abhängigkeiten...")
    if not run_command("apt install -y make gcc build-essential dkms"):
         print_error("Fehler beim Installieren der Abhängigkeiten.")
         raise typer.Exit(code=1)
    
    filename = url.split("/")[-1]
    if not filename:
        filename = "nvidia-driver.run"

    print_status(f"Lade NVIDIA Treiber herunter ({filename})...")
    if not run_command(f"wget -O {filename} {url}"):
        print_error("Fehler beim Herunterladen des Treibers.")
        raise typer.Exit(code=1)
    
    run_command(f"chmod +x {filename}")

    print_status("Installiere NVIDIA Treiber (dies kann eine Weile dauern)...")
    try:
        # --dkms sorgt für automatische Updates bei Kernel-Updates
        subprocess.run([f"./{filename}", "--dkms"], check=True)
    except subprocess.CalledProcessError:
        print_error("Treiber-Installation fehlgeschlagen.")
        raise typer.Exit(code=1)

    print_status("Installiere nvtop...")
    run_command("apt install -y nvtop")
    
    print_success("Treiber-Installation abgeschlossen!")
    print("")
    print_error("WICHTIG: Ein Systemneustart ist ZWINGEND erforderlich, bevor die GPU genutzt werden kann.")
    
    if questionary.confirm("Möchtest du das System jetzt neu starten?", default=False).ask():
        print_status("System wird neu gestartet...")
        run_command("reboot")
    else:
        print_status("Bitte starte das System manuell neu (Befehl: reboot), bevor du 'dvm gpu setup-docker' ausführst.")
@app.command("setup-docker")
def setup_docker():
    """Konfiguriert Docker für die Nutzung der NVIDIA GPU."""
    print_status("Richte NVIDIA Container Toolkit ein...")

    # Repository hinzufügen
    print_status("Füge NVIDIA Container Toolkit Repository hinzu...")
    cmd1 = "curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit.gpg"
    cmd2 = "curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit.gpg] https://#g' | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list"
    
    try:
        subprocess.run(cmd1, shell=True, check=True)
        subprocess.run(cmd2, shell=True, check=True)
    except subprocess.CalledProcessError:
        print_error("Fehler beim Hinzufügen des NVIDIA Repositories.")
        raise typer.Exit(code=1)

    print_status("Aktualisiere apt und installiere nvidia-container-toolkit...")
    run_command("apt update")
    if not run_command("apt install -y nvidia-container-toolkit"):
        print_error("Fehler beim Installieren von nvidia-container-toolkit.")
        raise typer.Exit(code=1)

    print_status("Konfiguriere Docker Runtime...")
    if not run_command("nvidia-ctk runtime configure --runtime=docker"):
        print_error("Fehler beim Konfigurieren der Docker Runtime.")
        raise typer.Exit(code=1)
    
    print_status("Starte Docker neu...")
    run_command("systemctl restart docker")

    print_status("Teste GPU Durchreichung mit Docker Container...")
    try:
        subprocess.run(["docker", "run", "--rm", "--gpus", "all", "nvidia/cuda:12.3.0-base-ubuntu22.04", "nvidia-smi"], check=True)
        print_success("Docker GPU Durchreichung funktioniert!")
    except subprocess.CalledProcessError:
        print_error("Docker GPU Test fehlgeschlagen.")

@app.command("setup-persistence")
def setup_persistence():
    """Aktiviert den NVIDIA Persistence Modus via Cron."""
    print_status("Richte Persistence Modus Cronjob ein...")
    
    cron_cmd = "@reboot sleep 30 && /usr/bin/nvidia-smi -pm 1 >> /var/log/nvidia-persistence.log 2>&1"
    
    # Prüfen ob bereits vorhanden
    try:
        current_crontab = subprocess.check_output("crontab -l", shell=True, text=True).strip()
    except subprocess.CalledProcessError:
        current_crontab = ""
    
    if cron_cmd in current_crontab:
        print_status("Persistence Cronjob existiert bereits.")
    else:
        new_crontab = f"{current_crontab}\n{cron_cmd}\n"
        try:
            process = subprocess.Popen("crontab -", shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            stdout, stderr = process.communicate(input=new_crontab)
            if process.returncode == 0:
                print_success("Persistence Cronjob hinzugefügt.")
            else:
                print_error(f"Fehler beim Hinzufügen des Cronjobs: {stderr}")
                raise typer.Exit(code=1)
        except Exception as e:
            print_error(f"Fehler beim Aktualisieren der Crontab: {e}")
            raise typer.Exit(code=1)

@app.command("toggle-hold")
def toggle_update_hold():
    """Sperrt oder entsperrt NVIDIA Treiber für alle APT Updates (apt-mark hold/unhold)."""
    print_status("Prüfe aktuellen Hold-Status der NVIDIA Pakete...")
    
    try:
        # dpkg-query to find all installed nvidia/cuda packages
        result = subprocess.run("dpkg-query -f '${Package}\\n' -W", shell=True, capture_output=True, text=True)
        installed_packages = result.stdout.strip().splitlines()
        
        import re
        regexes = [re.compile(r'^nvidia-driver.*'), re.compile(r'^libnvidia-.*'), re.compile(r'^cuda.*'), re.compile(r'^libcuda.*')]
        
        nvidia_packages = []
        for pkg in installed_packages:
            if any(r.match(pkg) for r in regexes):
                nvidia_packages.append(pkg)
                
    except Exception as e:
        print_error(f"Fehler beim Suchen der NVIDIA Pakete: {e}")
        raise typer.Exit(code=1)
        
    if not nvidia_packages:
        print_error("Keine installierten NVIDIA bzw. CUDA Pakete gefunden.")
        raise typer.Exit(code=1)
        
    # Check if they are held
    held_result = subprocess.run("apt-mark showhold", shell=True, capture_output=True, text=True)
    held_packages = held_result.stdout.strip().splitlines()
    
    # Are any of our nvidia packages held?
    currently_held = [pkg for pkg in nvidia_packages if pkg in held_packages]
    
    if currently_held:
        print_status(f"Es sind aktuell [yellow]{len(currently_held)}[/yellow] NVIDIA Pakete gesperrt (Hold).")
        action = questionary.select(
            "Was möchtest du tun?",
            choices=["Nichts ändern", "Sperre aufheben (Bereit für Updates)"]
        ).ask()
        
        if action == "Sperre aufheben (Bereit für Updates)":
            cmd = f"apt-mark unhold {' '.join(currently_held)}"
            if run_command(cmd, desc="Hebe Hold-Status auf"):
                print_success("Sperre erfolgreich aufgehoben. Die Treiber werden beim nächsten 'apt upgrade' aktualisiert.")
            else:
                print_error("Fehler beim Aufheben der Sperre.")
    else:
        print_status(f"Es wurden [blue]{len(nvidia_packages)}[/blue] NVIDIA Pakete gefunden. Diese sind [bold green]NICHT gesperrt[/bold green] und werden bei 'apt upgrade' aktualisiert.")
        action = questionary.select(
            "Was möchtest du tun?",
            choices=["Sperren (generell bei allen Updates ausschließen)", "Nichts ändern"]
        ).ask()
        
        if action == "Sperren (generell bei allen Updates ausschließen)":
            cmd = f"apt-mark hold {' '.join(nvidia_packages)}"
            if run_command(cmd, desc="Setze Hold-Status"):
                print_success("Die Treiber wurden erfolgreich gesperrt und werden bei zukünftigen Updates (auch manuell) ignoriert.")
            else:
                print_error("Fehler beim Setzen der Sperre.")


# --------------------------------------------------------------------------
# AMD: amdgpu_top (https://github.com/Umio-Yasuno/amdgpu_top)
# --------------------------------------------------------------------------

AMDG_TOP_RELEASE_API = "https://api.github.com/repos/Umio-Yasuno/amdgpu_top/releases/latest"
AMDG_TOP_ARCHES = ("amd64", "arm64")


def _amd_gpu_present() -> bool:
    """Prüft per lspci, ob eine AMD GPU im System vorhanden ist."""
    try:
        result = subprocess.run(["lspci"], capture_output=True, text=True)
    except Exception:
        return False

    if result.returncode != 0:
        return False

    gpu_pattern = re.compile(r"(VGA|Display|3D)", re.IGNORECASE)
    amd_pattern = re.compile(r"(AMD|ATI|Advanced Micro Devices)", re.IGNORECASE)
    for line in result.stdout.splitlines():
        if gpu_pattern.search(line) and amd_pattern.search(line):
            return True
    return False


def _amdgpu_top_installed_version() -> Optional[str]:
    """Liefert die installierte amdgpu-top Version (z.B. '0.11.5-1') oder None."""
    try:
        result = subprocess.run(
            ["dpkg-query", "-W", "-f=${db:Status-Abbrev}|${Version}", "amdgpu-top"],
            capture_output=True,
            text=True,
        )
    except Exception:
        return None

    if result.returncode != 0:
        return None

    # Nur wirklich installierte Pakete ("ii"), nicht entfernte mit Restkonfiguration ("rc")
    status, _, version = result.stdout.strip().partition("|")
    if not status.startswith("ii"):
        return None
    return version.strip() or None


def _fetch_latest_release() -> dict:
    """Holt das neueste amdgpu_top Release von der GitHub API."""
    request = urllib.request.Request(
        AMDG_TOP_RELEASE_API,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "dvm-cli",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 403:
            print_error("GitHub API verweigert den Zugriff (HTTP 403, evtl. Rate-Limit erreicht). Bitte später erneut versuchen.")
        else:
            print_error(f"GitHub Release konnte nicht abgerufen werden (HTTP {e.code}).")
        raise typer.Exit(code=1)
    except urllib.error.URLError as e:
        print_error(f"Verbindung zu GitHub fehlgeschlagen: {e.reason}")
        raise typer.Exit(code=1)
    except ValueError as e:
        print_error(f"Antwort der GitHub API konnte nicht gelesen werden: {e}")
        raise typer.Exit(code=1)


def _select_asset(release: dict, arch: str, gui: bool) -> dict:
    """Wählt das passende .deb-Asset (GUI oder ohne GUI) für die Architektur aus."""
    if arch not in AMDG_TOP_ARCHES:
        print_error(f"Nicht unterstützte Architektur: {arch} (unterstützt werden amd64 und arm64).")
        raise typer.Exit(code=1)

    if gui:
        pattern = re.compile(r"^amdgpu-top_[0-9][0-9.]*-[0-9]+_" + re.escape(arch) + r"\.deb$")
    else:
        pattern = re.compile(r"^amdgpu-top_without_gui_[0-9][0-9.]*-[0-9]+_" + re.escape(arch) + r"\.deb$")

    assets = release.get("assets") or []
    matches = [asset for asset in assets if pattern.match(asset.get("name") or "")]

    if len(matches) != 1:
        variante = "mit GUI" if gui else "ohne GUI"
        print_error(f"Kein eindeutiges amdgpu_top Paket ({variante}, {arch}) im Release gefunden ({len(matches)} Treffer).")
        raise typer.Exit(code=1)

    return matches[0]


def _deb_arch() -> str:
    """Ermittelt die Debian-Architektur (amd64/arm64)."""
    try:
        result = subprocess.run(["dpkg", "--print-architecture"], capture_output=True, text=True)
    except Exception as e:
        print_error(f"Architektur konnte nicht ermittelt werden: {e}")
        raise typer.Exit(code=1)

    arch = result.stdout.strip()
    if result.returncode != 0 or arch not in AMDG_TOP_ARCHES:
        print_error(f"Nicht unterstützte Architektur: {arch or 'unbekannt'} (unterstützt werden amd64 und arm64).")
        raise typer.Exit(code=1)
    return arch


def _sha256_of(path: str) -> str:
    """Berechnet die SHA256-Prüfsumme einer Datei."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download_asset(asset: dict, target_dir: str) -> str:
    """Lädt ein Release-Asset in target_dir und liefert den lokalen Pfad zurück."""
    name = asset.get("name") or "amdgpu-top.deb"
    url = asset.get("browser_download_url")
    if not url:
        print_error("Release-Asset enthält keine Download-URL.")
        raise typer.Exit(code=1)

    target = os.path.join(target_dir, name)
    size = asset.get("size")
    size_hint = f", ca. {size / 1024:.0f} KB" if isinstance(size, int) else ""
    print_status(f"Lade {name} herunter{size_hint}...")

    try:
        with urllib.request.urlopen(url, timeout=120) as response, open(target, "wb") as fh:
            shutil.copyfileobj(response, fh)
    except Exception as e:
        print_error(f"Download fehlgeschlagen: {e}")
        raise typer.Exit(code=1)

    return target


@app.command("amd-install")
def install_amdgpu_top(
    gui: bool = typer.Option(False, "--gui", help="Variante mit GUI installieren (zieht GUI-Bibliotheken nach)"),
    force: bool = typer.Option(False, "--force", help="Auch neu installieren, wenn die Version aktuell ist"),
):
    """Installiert oder aktualisiert amdgpu_top (AMD GPU Monitor) aus dem offiziellen GitHub-Release."""
    if not _amd_gpu_present():
        print_status("[yellow]Keine AMD GPU erkannt.[/yellow]")
        if not questionary.confirm("Trotzdem installieren?", default=False).ask():
            print_error("Installation abgebrochen.")
            return

    release = _fetch_latest_release()
    tag = (release.get("tag_name") or "").strip()
    version = tag[1:] if tag.startswith("v") else tag
    if not version:
        print_error("Das Release enthält keine gültige Versionsnummer.")
        raise typer.Exit(code=1)

    installed = _amdgpu_top_installed_version()
    if not force and installed and (installed == version or installed.startswith(version + "-")):
        print_success(f"amdgpu_top {version} ist bereits aktuell.")
        return

    arch = _deb_arch()
    asset = _select_asset(release, arch, gui)

    with tempfile.TemporaryDirectory() as tmpdir:
        path = _download_asset(asset, tmpdir)

        digest = asset.get("digest") or ""
        if digest.startswith("sha256:"):
            expected = digest.split(":", 1)[1].strip().lower()
            actual = _sha256_of(path)
            if actual != expected:
                print_error("Prüfsumme (SHA256) stimmt nicht überein. Installation abgebrochen.")
                raise typer.Exit(code=1)
            print_success("Prüfsumme (SHA256) verifiziert.")
        else:
            print_status("[yellow]Keine Prüfsumme verfügbar.[/yellow]")

        print_status(f"Installiere amdgpu_top {version} (Architektur: {arch}, GUI: {'ja' if gui else 'nein'})...")
        if not run_command(f"sudo apt install -y {shlex.quote(path)}", desc=f"Installiere amdgpu_top {version} ..."):
            print_error("Installation von amdgpu_top fehlgeschlagen.")
            raise typer.Exit(code=1)

    print_success(f"amdgpu_top {version} wurde installiert.")
    print_status("Starten mit: dvm gpu amd-top  (oder direkt: amdgpu_top, amdgpu_top --smi)")
    print_status("Updates: 'dvm gpu amd-install' erneut ausführen.")


@app.command("amd-top")
def run_amdgpu_top(smi: bool = typer.Option(False, "--smi", help="Einfache Übersicht wie nvidia-smi")):
    """Startet amdgpu_top (TUI) zur Überwachung der AMD GPU."""
    if shutil.which("amdgpu_top") is None:
        print_status("[yellow]amdgpu_top ist nicht installiert.[/yellow]")
        if questionary.confirm("amdgpu_top ist nicht installiert. Jetzt installieren?", default=True).ask():
            install_amdgpu_top(gui=False, force=False)
        else:
            return

        if shutil.which("amdgpu_top") is None:
            print_error("amdgpu_top ist weiterhin nicht verfügbar.")
            raise typer.Exit(code=1)

    cmd = ["amdgpu_top"] + (["--smi"] if smi else [])
    print_status("Starte amdgpu_top ... (Beenden mit 'q' oder Strg+C)")
    try:
        result = subprocess.run(cmd)
    except KeyboardInterrupt:
        return
    except FileNotFoundError:
        print_error("amdgpu_top wurde nicht gefunden.")
        raise typer.Exit(code=1)

    if result.returncode != 0:
        print_status("[yellow]amdgpu_top wurde mit Fehler beendet. Einige Werte benötigen evtl. Root-Rechte.[/yellow]")
        print("Versuche: sudo amdgpu_top")


@app.command("amd-uninstall")
def uninstall_amdgpu_top():
    """Entfernt amdgpu_top (AMD GPU Monitor) vom System."""
    installed = _amdgpu_top_installed_version()
    if not installed:
        print_status("amdgpu_top ist nicht installiert.")
        return

    print_status(f"Installierte Version: {installed}")
    if not questionary.confirm("amdgpu_top wirklich entfernen?", default=False).ask():
        print_error("Deinstallation abgebrochen.")
        return

    if not run_command("sudo apt remove -y amdgpu-top", desc="Entferne amdgpu_top ..."):
        print_error("Deinstallation von amdgpu_top fehlgeschlagen.")
        raise typer.Exit(code=1)

    print_success("amdgpu_top wurde entfernt.")

