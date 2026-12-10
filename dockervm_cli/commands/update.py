import typer
import os
import sys
import subprocess
from dockervm_cli.utils import run_command, console, get_docker_compose_cmd, DVM_BASE_PATH

app = typer.Typer(help="System- und Anwendungs-Updates verwalten.")

@app.command("system")
def update_system():
    """
    Aktualisiert Ubuntu Systempakete und Kernel.
    Entspricht apt update && apt upgrade.
    """
    import re
    
    console.print("[bold green]Starte System-Update...[/bold green]")
    
    # Apply Blacklist Holds from Unattended-Upgrades Config
    blacklist_file = "/etc/apt/apt.conf.d/51unattended-upgrades-blacklist"
    console.print(f"[dim]Prüfe Blacklist-Datei: {blacklist_file}[/dim]")
    
    if os.path.exists(blacklist_file):
        try:
            with open(blacklist_file, "r") as f:
                content = f.read()
            
            console.print(f"[dim]Blacklist-Datei gefunden, Inhalt: {len(content)} Zeichen[/dim]")
            
            # Extract regex patterns (simple parsing)
            # Looks for "package-name"; inside Unattended-Upgrade::Package-Blacklist { ... };
            # We assume standard formatting we wrote
            matches = re.findall(r'"([^"]+)";', content)
            
            if matches:
                console.print(f"[blue]Gefundene Blacklist-Muster ({len(matches)}): {', '.join(matches)}[/blue]")
                
                # Get all installed packages
                result = subprocess.run("dpkg-query -f '${Package}\\n' -W", shell=True, capture_output=True, text=True)
                installed_packages = result.stdout.splitlines()
                console.print(f"[dim]Installierte Pakete: {len(installed_packages)}[/dim]")
                
                packages_to_hold = []
                for pattern in matches:
                    try:
                        regex = re.compile(pattern)
                        for pkg in installed_packages:
                            if regex.match(pkg):
                                packages_to_hold.append(pkg)
                    except re.error as regex_err:
                        console.print(f"[red]Ungültiges Regex-Muster '{pattern}': {regex_err}[/red]")
                
                if packages_to_hold:
                    # Deduplicate
                    packages_to_hold = list(set(packages_to_hold))
                    
                    console.print(f"[yellow]Folgende Pakete auf der Blacklist wurden gefunden:[/yellow] {', '.join(packages_to_hold)}")
                    import questionary
                    if questionary.confirm("Möchtest du diese Pakete trotzdem aktualisieren? (Blacklist ignorieren)", default=False).ask():
                        console.print("[red]Entferne Hold für Update...[/red]")
                        unhold_cmd = f"sudo apt-mark unhold {' '.join(packages_to_hold)}"
                        run_command(unhold_cmd, desc="Entferne Hold Status")
                    else:
                        hold_cmd = f"sudo apt-mark hold {' '.join(packages_to_hold)}"
                        if run_command(hold_cmd, desc=f"Setze Hold für {len(packages_to_hold)} Pakete der Blacklist"):
                            console.print(f"[yellow]Gehaltene Pakete:[/yellow] {', '.join(packages_to_hold)}")
                else:
                    console.print("[dim]Keine installierten Pakete entsprechen den Blacklist-Mustern.[/dim]")
            else:
                console.print("[dim]Keine Blacklist-Muster in der Datei gefunden.[/dim]")
        except Exception as e:
            console.print(f"[red]Fehler beim Anwenden der Blacklist Holds: {e}[/red]")
    else:
        console.print("[dim]Keine Blacklist-Datei vorhanden - überspringe Blacklist-Prüfung.[/dim]")

    # Check for root privileges (can be done in a decorator, but simple check here first)
    # in real scenarios, use os.geteuid() == 0 check or similar
    
    # 1. Clean
    run_command("sudo apt clean -y", desc="Bereinige apt Cache")
    run_command("sudo apt autoremove -y", desc="Entferne ungenutzte Pakete")
    
    # 2. Update
    if not run_command("sudo apt update -y", desc="Aktualisiere Paketlisten"):
        raise typer.Exit(code=1)
    
    # 3. Upgrade
    if not run_command("sudo apt upgrade -y", desc="Aktualisiere Pakete"):
        raise typer.Exit(code=1)
        
    console.print("[bold green]System-Update abgeschlossen![/bold green]")


@app.command("self")
def update_self():
    """
    Aktualisiert das dvm CLI Tool selbst via Git und reinstalliert es.
    """
    import os
    
    # Read repo path saved during setup.sh installation
    repo_path_file = "/etc/dvm/repo_path"
    if not os.path.exists(repo_path_file):
        console.print(f"[bold red]Repo-Pfad nicht gefunden ({repo_path_file}). Bitte setup.sh erneut ausführen.[/bold red]")
        raise typer.Exit(code=1)
    
    with open(repo_path_file, "r") as f:
        repo_dir = f.read().strip()
    
    if not os.path.isdir(repo_dir):
        console.print(f"[bold red]Repo-Verzeichnis existiert nicht: {repo_dir}[/bold red]")
        raise typer.Exit(code=1)
    
    console.print(f"[bold blue]Aktualisiere dvm CLI... ({repo_dir})[/bold blue]")
    
    update_cmd = f"cd {repo_dir} && git fetch origin && git reset --hard origin/main && git clean -fd"
    if run_command(update_cmd, desc="Ziehe neueste Änderungen von Git (Erzwinge Sync mit main)"):
        # Use sys.executable to ensure we use the same python environment as the running script
        python_exe = sys.executable
        
        # Find a mount with sufficient free space for pip's temp files.
        # This is needed when /tmp (on root FS) is full.
        pip_env = os.environ.copy()
        try:
            df_result = subprocess.run(
                ["df", "-x", "tmpfs", "-x", "devtmpfs", "-x", "overlay", "-x", "squashfs", "--output=avail,target", "-B1"],
                capture_output=True, text=True
            )
            best_mount = None
            best_avail = 0
            for line in df_result.stdout.strip().splitlines()[1:]:
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        avail = int(parts[0])
                        mount = parts[1]
                        if mount == "/" :
                            continue  # skip root if it's full
                        if avail > best_avail:
                            best_avail = avail
                            best_mount = mount
                    except ValueError:
                        pass
            
            # Only redirect TMPDIR if we found a better location with >500MB free
            if best_mount and best_avail > 500 * 1024 * 1024:
                tmp_dir = os.path.join(best_mount, ".pip_tmp")
                os.makedirs(tmp_dir, exist_ok=True)
                pip_env["TMPDIR"] = tmp_dir
                console.print(f"[dim]Verwende temporäres Verzeichnis auf {best_mount} (TMPDIR={tmp_dir})[/dim]")
        except Exception as e:
            console.print(f"[dim]TMPDIR-Erkennung fehlgeschlagen, verwende Standard: {e}[/dim]")
        
        # Ensure uv is installed
        if subprocess.run("command -v uv", shell=True, capture_output=True).returncode != 0:
            console.print("[dim]Installiere uv (Fast Python Package Installer)...[/dim]")
            subprocess.run("curl -LsSf https://astral.sh/uv/install.sh | sudo env CARGO_DIST_FORCE_INSTALL_DIR=/usr/local/bin sh", shell=True, check=True)

        install_cmd = f"cd {repo_dir} && uv pip install --python {python_exe} --reinstall ."
        result = subprocess.run(install_cmd, shell=True, env=pip_env)
        
        # Cleanup temp dir if we created one
        if "TMPDIR" in pip_env:
            try:
                import shutil
                shutil.rmtree(pip_env["TMPDIR"], ignore_errors=True)
            except Exception:
                pass
        
        if result.returncode == 0:
            # Shell-Alias-Block mit dem NEU installierten CLI neu schreiben.
            # Der erste Update-Lauf aus einer alten Version wird durch
            # auto_ensure_alias_block() beim naechsten dvm-Start abgedeckt.
            try:
                alias_cmd = [
                    os.path.join(os.path.dirname(python_exe), "dvm"),
                    "shell", "aliases",
                ]
                # Nur ohne TTY (Cron) still arbeiten; interaktiv darf sudo
                # nach dem Passwort fragen und die Aenderungen anzeigen.
                if not sys.stdin.isatty():
                    alias_cmd.append("--quiet")
                subprocess.run(alias_cmd, check=False)
            except Exception:
                pass
            console.print("[dim]Laufende Shells laden die Aliase beim nächsten Prompt automatisch neu. Falls die Aliase noch ganz fehlen: neue Shell öffnen (exec $SHELL).[/dim]")
            console.print("[bold green]Update erfolgreich! Bitte starten Sie das CLI neu.[/bold green]")
        else:
            console.print("[bold red]Fehler bei der Installation des Updates.[/bold red]")
            raise typer.Exit(code=1)
    else:
        console.print("[bold red]Fehler beim Git Pull.[/bold red]")
        raise typer.Exit(code=1)


@app.command("cron")
def configure_self_cron():
    """
    Konfiguriert einen Cron-Job für automatische Self-Updates.
    """
    import questionary
    import getpass
    
    console.print("[bold blue]Konfiguration automatischer Self-Updates (Cron)[/bold blue]")
    
    # Check if dvm is available in path or use absolute path
    dvm_path = "/usr/local/bin/dvm"
    if not os.path.exists(dvm_path):
        console.print(f"[yellow]Warnung: {dvm_path} nicht gefunden. Suche im PATH...[/yellow]")
        import shutil
        dvm_path = shutil.which("dvm")
        if not dvm_path:
             console.print("[bold red]dvm Befehl nicht gefunden. Bitte sicherstellen, dass dvm installiert ist.[/bold red]")
             raise typer.Exit(code=1)
    
    console.print(f"[dim]Verwende dvm Pfad: {dvm_path}[/dim]")
    
    # Log file location
    user = getpass.getuser()
    log_file = f"/home/{user}/dvm_update.log" if user != "root" else "/var/log/dvm_update.log"
    
    # 1. Frequency
    frequency = questionary.select(
        "Wie oft sollen Updates geprüft werden?",
        choices=[
            "Täglich (um 04:00 Uhr)",
            "Wöchentlich (Sonntags um 04:00 Uhr)",
            "Deaktivieren (Cron entfernen)"
        ]
    ).ask()
    
    cron_cmd = f"{dvm_path} update self >> {log_file} 2>&1"
    
    # 2. Manage Crontab
    try:
        # Get current crontab
        result = subprocess.run("crontab -l", shell=True, capture_output=True, text=True)
        current_crontab = result.stdout.strip().splitlines()
        
        # Filter out existing dvm update jobs
        new_crontab = [line for line in current_crontab if "dvm update self" not in line]
        
        if frequency == "Deaktivieren (Cron entfernen)":
            if len(new_crontab) < len(current_crontab):
                console.print("[yellow]Bestehender Cron-Job entfernt.[/yellow]")
            else:
                console.print("[dim]Kein bestehender Cron-Job gefunden.[/dim]")
        else:
            # Add new job
            if frequency == "Täglich (um 04:00 Uhr)":
                schedule = "0 4 * * *"
            else: # Weekly
                schedule = "0 4 * * 0"
                
            job = f"{schedule} {cron_cmd}"
            new_crontab.append(job)
            new_crontab.append("") # Ensure newline at end
            
            console.print(f"[green]Füge Cron-Job hinzu:[/green] {job}")
            console.print(f"[dim]Log-Datei: {log_file}[/dim]")
            
        # Write back
        new_crontab_str = "\n".join(new_crontab) + "\n"
        
        # Use subprocess to write to crontab via stdin
        run_result = subprocess.run(
            "crontab -", 
            input=new_crontab_str, 
            shell=True, 
            text=True, 
            capture_output=True
        )
        
        if run_result.returncode == 0:
            console.print("[bold green]Crontab erfolgreich aktualisiert![/bold green]")
        else:
            console.print(f"[bold red]Fehler beim Schreiben der Crontab: {run_result.stderr}[/bold red]")
            
    except Exception as e:
        console.print(f"[bold red]Fehler bei der Cron-Konfiguration: {e}[/bold red]")


@app.command("auto")
def configure_unattended():
    """
    Aktiviert automatische Sicherheitsupdates mittels unattended-upgrades (Empfohlen).
    """
    import questionary
    
    console.print("[bold blue]Aktiviere Unattended Upgrades...[/bold blue]")
    
    # 1. Prepare Configuration First (to fix potentially broken files before apt runs)
    
    # Auto-Upgrade Config
    config_content = 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n'
    
    # Blacklist Config Prompt
    console.print("\\n[bold yellow]Paket Blacklist Konfiguration[/bold yellow]")
    console.print("Du kannst verhindern, dass bestimmte Pakete automatisch aktualisiert werden, um die Stabilität zu gewährleisten.")
    
    common_packages = [
        questionary.Choice("NVIDIA Treiber (nvidia-driver, libnvidia-.*)", checked=True),
        questionary.Choice("CUDA Toolkit (cuda, libcuda.*)", checked=True),
        questionary.Choice("Docker Engine (docker-ce, docker-ce-cli)", checked=False),
        questionary.Choice("Containerd (containerd.io)", checked=False),
    ]
    
    selected = questionary.checkbox(
        "Wähle Pakete für die Blacklist:",
        choices=common_packages
    ).ask()
    
    blacklist_regex = []
    if "NVIDIA Treiber (nvidia-driver, libnvidia-.*)" in selected:
        blacklist_regex.append('"nvidia-driver";')
        blacklist_regex.append('"libnvidia-.*";')
    if "CUDA Toolkit (cuda, libcuda.*)" in selected:
        blacklist_regex.append('"cuda";')
        blacklist_regex.append('"libcuda.*";')
    if "Docker Engine (docker-ce, docker-ce-cli)" in selected:
        blacklist_regex.append('"docker-ce";')
        blacklist_regex.append('"docker-ce-cli";')

    if "Containerd (containerd.io)" in selected:
        blacklist_regex.append('"containerd.io";')
        
    # Custom Regex Input
    custom = questionary.text("Gib eigene Regex für die Blacklist ein (kommagetrennt, leer lassen zum Überspringen):").ask()
    if custom:
        for item in custom.split(","):
            clean_item = item.strip()
            if clean_item:
                blacklist_regex.append(f'"{clean_item}";')

    # Package Search
    if questionary.confirm("Möchtest du nach installierten Paketen für die Blacklist suchen?").ask():
        console.print("[blue]Lade installierte Pakete...[/blue]")
        try:
            # Get list of installed packages
            # dpkg-query doesn't use apt config, so it should be safe even if config is broken
            result = subprocess.run("dpkg-query -f '${Package}\\n' -W", shell=True, capture_output=True, text=True)
            installed_packages = result.stdout.splitlines()
            
            while True:
                pkg = questionary.autocomplete(
                    "Tippe zum Suchen eines Pakets (TAB zum Vervollständigen):",
                    choices=installed_packages
                ).ask()
                
                if pkg:
                    console.print(f"[green]{pkg} zur Blacklist hinzugefügt.[/green]")
                    blacklist_regex.append(f'"{pkg}";')
                
                if not questionary.confirm("Nach einem weiteren Paket suchen?").ask():
                    break
        except Exception as e:
            console.print(f"[bold red]Fehler beim Abrufen der Pakete: {e}[/bold red]")
    
    # 2. Write Configurations
    console.print("[blue]Schreibe Konfigurationen...[/blue]")
    try:
        import tempfile
        # Write 20auto-upgrades
        with tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False) as f:
            f.write(config_content)
            tmp_auto = f.name
        run_command(f"sudo mv {tmp_auto} /etc/apt/apt.conf.d/20auto-upgrades", desc="Schreibe Auto-Upgrade Config")
        
        # Write Blacklist
        if blacklist_regex:
            blacklist_content = 'Unattended-Upgrade::Package-Blacklist {\n' + '\n    '.join(blacklist_regex) + '\n};\n'
            with tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False) as f:
                f.write(blacklist_content)
                tmp_blacklist = f.name
            run_command(f"sudo mv {tmp_blacklist} /etc/apt/apt.conf.d/51unattended-upgrades-blacklist", desc="Schreibe Blacklist Config")
        else:
            # Ensure file is empty/removed if no blacklist
            if os.path.exists("/etc/apt/apt.conf.d/51unattended-upgrades-blacklist"):
                 run_command("sudo rm /etc/apt/apt.conf.d/51unattended-upgrades-blacklist", desc="Entferne leere Blacklist")
        
    except Exception as e:
         console.print(f"[bold red]Fehler beim Schreiben der Konfigurationen: {e}[/bold red]")
         return # Stop if we can't write config

    # 3. Install Package (NOW it should be safe to run apt)
    if run_command("sudo apt install -y unattended-upgrades", desc="Installiere unattended-upgrades"):
        # Ensure service is running
        run_command("sudo systemctl enable --now unattended-upgrades", desc="Starte unattended-upgrades Service")
        console.print("[bold green]Unattended Upgrades erfolgreich aktiviert und konfiguriert![/bold green]")
    else:
        console.print("[bold red]Fehler bei der Installation. Bitte manuelle Prüfung (sudo apt install -f).[/bold red]")



@app.command("blacklist")
def configure_blacklist():
    """
    Konfiguriert gezielt Ausnahmen (Blacklist) für System-Updates, ohne Auto-Updates zwingend nutzen zu müssen.
    """
    import questionary
    import os
    import subprocess
    import tempfile
    import re
    
    console.print("[bold blue]Paket Blacklist Konfiguration[/bold blue]")
    console.print("Hier kannst du verhindern, dass bestimmte Pakete bei 'dvm update system' automatisch aktualisiert werden.")
    
    blacklist_file = "/etc/apt/apt.conf.d/51unattended-upgrades-blacklist"
    existing_regexes = []
    
    # Read existing blacklist
    if os.path.exists(blacklist_file):
        try:
            with open(blacklist_file, "r") as f:
                content = f.read()
            matches = re.findall(r'"([^"]+)";', content)
            if matches:
                existing_regexes = matches
                console.print(f"\\n[green]Gefundene existierende Blacklist-Einträge ({len(existing_regexes)}):[/green]")
                for r in existing_regexes:
                    console.print(f"  - {r}")
                console.print("")
        except Exception as e:
            console.print(f"[yellow]Konnte existierende Blacklist nicht lesen: {e}[/yellow]")

    common_packages = [
        questionary.Choice("NVIDIA Treiber (nvidia-driver, libnvidia-.*)", checked=True if ("nvidia-driver" in existing_regexes) else False),
        questionary.Choice("CUDA Toolkit (cuda, libcuda.*)", checked=True if ("cuda" in existing_regexes) else False),
        questionary.Choice("Docker Engine (docker-ce, docker-ce-cli)", checked=True if ("docker-ce" in existing_regexes) else False),
        questionary.Choice("Containerd (containerd.io)", checked=True if ("containerd.io" in existing_regexes) else False),
    ]
    
    # Add other existing regexes that are not part of common packages as choices
    common_regexes_check = ["nvidia-driver", "libnvidia-.*", "cuda", "libcuda.*", "docker-ce", "docker-ce-cli", "containerd.io"]
    custom_existing_choices = []
    for r in existing_regexes:
        if r not in common_regexes_check:
             # Pre-check existing custom entries so the user can uncheck them to remove
             custom_existing_choices.append(questionary.Choice(f"⭐ Eigener Eintrag: {r}", checked=True))
             
    all_choices = common_packages + custom_existing_choices
    
    selected = questionary.checkbox(
        "Aktiviere Pakete für die Blacklist (Ausgewählte = Blockiert):",
        choices=all_choices
    ).ask()
    
    if selected is None:
        console.print("[yellow]Abgebrochen.[/yellow]")
        return
        
    blacklist_regex = []
    if "NVIDIA Treiber (nvidia-driver, libnvidia-.*)" in selected:
        blacklist_regex.append('"nvidia-driver";')
        blacklist_regex.append('"libnvidia-.*";')
    if "CUDA Toolkit (cuda, libcuda.*)" in selected:
        blacklist_regex.append('"cuda";')
        blacklist_regex.append('"libcuda.*";')
    if "Docker Engine (docker-ce, docker-ce-cli)" in selected:
        blacklist_regex.append('"docker-ce";')
        blacklist_regex.append('"docker-ce-cli";')

    if "Containerd (containerd.io)" in selected:
        blacklist_regex.append('"containerd.io";')
        
    # Re-add selected custom entries
    for choice in selected:
         if choice.startswith("⭐ Eigener Eintrag: "):
              entry = choice.replace("⭐ Eigener Eintrag: ", "").strip()
              blacklist_regex.append(f'"{entry}";')
        
    # Custom Regex Input (for new ones)
    custom = questionary.text("Gib NEUE eigene Regex für die Blacklist ein (kommagetrennt, leer lassen zum Überspringen):").ask()
    if custom:
        for item in custom.split(","):
            clean_item = item.strip()
            if clean_item:
                blacklist_regex.append(f'"{clean_item}";')

    # Package Search (for new ones)
    if questionary.confirm("Möchtest du in den installierten Paketen suchen, um weitere Pakete hinzuzufügen?").ask():
        console.print("[blue]Lade installierte Pakete...[/blue]")
        try:
            result = subprocess.run("dpkg-query -f '${Package}\\n' -W", shell=True, capture_output=True, text=True)
            installed_packages = result.stdout.splitlines()
            
            while True:
                pkg = questionary.autocomplete(
                    "Tippe zum Suchen eines Pakets (TAB zum Vervollständigen):",
                    choices=installed_packages
                ).ask()
                
                if pkg:
                    console.print(f"[green]{pkg} zur Blacklist hinzugefügt.[/green]")
                    blacklist_regex.append(f'"{pkg}";')
                
                if not questionary.confirm("Nach einem weiteren Paket suchen?").ask():
                    break
        except Exception as e:
            console.print(f"[bold red]Fehler beim Abrufen der Pakete: {e}[/bold red]")
            
    # Deduplicate before writing
    blacklist_regex = list(set(blacklist_regex))
            
    # Write Blacklist
    console.print("[blue]Schreibe Blacklist Konfiguration...[/blue]")
    try:
        if blacklist_regex:
            blacklist_content = 'Unattended-Upgrade::Package-Blacklist {\n' + '\n    '.join(blacklist_regex) + '\n};\n'
            with tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False) as f:
                f.write(blacklist_content)
                tmp_blacklist = f.name
            run_command(f"sudo mv {tmp_blacklist} /etc/apt/apt.conf.d/51unattended-upgrades-blacklist", desc="Schreibe Blacklist Config")
            console.print("[bold green]Blacklist erfolgreich aktualisiert![/bold green]")
        else:
            if os.path.exists("/etc/apt/apt.conf.d/51unattended-upgrades-blacklist"):
                 run_command("sudo rm /etc/apt/apt.conf.d/51unattended-upgrades-blacklist", desc="Entferne leere Blacklist")
                 console.print("[bold green]Blacklist geleert und entfernt![/bold green]")
            else:
                 console.print("[yellow]Keine Pakete ausgewählt, Blacklist bleibt leer.[/yellow]")
    except Exception as e:
         console.print(f"[bold red]Fehler beim Speichern der Blacklist: {e}[/bold red]")


@app.command("dockhand")
def update_dockhand():
    """
    Aktualisiert Dockhand Container (pull & up -d).
    """
    import os
    
    install_dir = f"{DVM_BASE_PATH}/dockhand"
    
    if not os.path.isdir(install_dir):
        console.print(f"[bold red]Dockhand Verzeichnis nicht gefunden unter {install_dir}. Ist es installiert?[/bold red]")
        raise typer.Exit(code=1)
        
    console.print("[bold blue]Aktualisiere Dockhand...[/bold blue]")
    
    # Docker Compose Pull
    compose_cmd = get_docker_compose_cmd()
    if not run_command(f"cd {install_dir} && sudo {compose_cmd} pull", desc="Ziehe neueste Images"):
        raise typer.Exit(code=1)
        
    # Docker Compose Up
    if run_command(f"cd {install_dir} && sudo {compose_cmd} up -d", desc="Starte Container neu"):
        console.print("[bold green]Dockhand erfolgreich aktualisiert![/bold green]")
    else:
        raise typer.Exit(code=1)


@app.command("mail")
def configure_mail():
    """
    Konfiguriert E-Mail-Benachrichtigungen (via msmtp SMTP-Relay).
    """
    import questionary
    
    console.print("[bold blue]Konfiguration E-Mail Benachrichtigungen (SMTP)[/bold blue]")
    
    # 1. Install Dependencies
    if not run_command("sudo apt install -y msmtp msmtp-mta bsd-mailx", desc="Installiere Mail-Tools (msmtp, bsd-mailx)"):
        console.print("[bold red]Fehler bei der Installation der Abhängigkeiten.[/bold red]")
        raise typer.Exit(code=1)
        
    # 2. SMTP Configuration
    console.print("\\n[yellow]SMTP Server Daten:[/yellow]")
    smtp_host = questionary.text("SMTP Server (z.B. smtp.gmail.com):").ask()
    smtp_port = questionary.text("SMTP Port:", default="587").ask()
    smtp_user = questionary.text("SMTP Benutzer / E-Mail:").ask()
    smtp_pass = questionary.password("SMTP Passwort:").ask()
    from_addr = questionary.text("Absender E-Mail:", default=smtp_user).ask()
    vm_name = questionary.text("Optional: Eigener Name für diese VM (für E-Mail Betreff, z.B. 'Docker-Node-1'):").ask()
    
    if not smtp_host or not smtp_user or not smtp_pass:
        console.print("[red]Alle Felder sind erforderlich![/red]")
        raise typer.Exit(code=1)
        
    msmtp_config = f"""# Set default values for all following accounts.
defaults
auth           on
tls            on
tls_trust_file /etc/ssl/certs/ca-certificates.crt
logfile        /var/log/msmtp.log

# Account
account        default
host           {smtp_host}
port           {smtp_port}
from           {from_addr}
user           {smtp_user}
password       {smtp_pass}
"""
    
    # Write msmtprc
    try:
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False) as f:
            f.write(msmtp_config)
            tmp_msmtp = f.name
            
        run_command(f"sudo mv {tmp_msmtp} /etc/msmtprc", desc="Schreibe SMTP Konfiguration")
        run_command("sudo chmod 600 /etc/msmtprc", desc="Setze Berechtigungen (600)")
        run_command("sudo ln -sf /usr/bin/msmtp /usr/sbin/sendmail", desc="Verlinke sendmail zu msmtp")
        
        # Create log file and ensure permissions so regular users can send mail via msmtp
        with tempfile.NamedTemporaryFile(mode="w", suffix=".log", delete=False) as f:
            f.write("")
            tmp_log = f.name
        run_command(f"sudo mv {tmp_log} /var/log/msmtp.log", desc="Erstelle Log-Datei")
        run_command("sudo chmod 666 /var/log/msmtp.log", desc="Setze Rechte für Log-Datei")
        
        # Disable AppArmor profile for msmtp which blocks writing to /var/log on Ubuntu
        if os.path.exists("/etc/apparmor.d/usr.bin.msmtp"):
            run_command("sudo ln -sf /etc/apparmor.d/usr.bin.msmtp /etc/apparmor.d/disable/", desc="Deaktiviere AppArmor für msmtp")
            run_command("sudo apparmor_parser -R /etc/apparmor.d/usr.bin.msmtp", check=False, desc="Lade AppArmor Profile neu")
    except Exception as e:
        console.print(f"[bold red]Fehler beim Speichern der Konfiguration: {e}[/bold red]")
        raise typer.Exit(code=1)
        
    # 3. Notification Preferences
    console.print("\\n[yellow]Benachrichtigungs-Einstellungen:[/yellow]")
    recipient = questionary.text("Empfänger E-Mail:", default=from_addr).ask()
    only_on_error = questionary.confirm("Nur bei Fehlern benachrichtigen?", default=True).ask()
    
    apt_conf_content = f'Unattended-Upgrade::Mail "{recipient}";\n'
    if vm_name:
        apt_conf_content += f'Unattended-Upgrade::MailReport "always";\n'
        apt_conf_content += f'DPkg::Post-Invoke {{"if [ -x /usr/bin/logger ]; then logger -t unattended-upgrades \'({vm_name})\'; fi";}};\n'
        # Currently unattended-upgrades doesn't have a direct Subject override variable,
        # but we can configure the sender or rely on the from_addr. 
        # A simpler approach is replacing the FROM address name:
        # e.g. "Docker-Node-1 <your@email.com>"
        # msmtp will parse this from the `from_addr` field if provided correctly.
    
    if only_on_error:
        apt_conf_content += 'Unattended-Upgrade::MailOnlyOnError "true";\n'
    else:
        apt_conf_content += 'Unattended-Upgrade::MailOnlyOnError "false";\n'
        
    try:
        with tempfile.NamedTemporaryFile(mode="w", suffix=".conf", delete=False) as f:
            f.write(apt_conf_content)
            tmp_email = f.name
        run_command(f"sudo mv {tmp_email} /etc/apt/apt.conf.d/51unattended-upgrades-email", desc="Aktiviere Unattended-Upgrades Benachrichtigung")
    except Exception as e:
         console.print(f"[bold red]Fehler: {e}[/bold red]")
         
    console.print("[bold green]Konfiguration abgeschlossen![/bold green]")
    
    # 4. Test Email
    if questionary.confirm("Test-E-Mail senden?").ask():
        console.print(f"[blue]Sende Test-E-Mail an {recipient}...[/blue]")
        subject_name = f" [{vm_name}]" if vm_name else ""
        
        email_content = f"""To: {recipient}
From: {from_addr}
Subject: DockerVM SMTP Test{subject_name}

Dies ist eine Test-Nachricht von DockerVM{subject_name}.
"""
        try:
            with tempfile.NamedTemporaryFile(mode="w", suffix=".eml", delete=False) as f:
                f.write(email_content)
                tmp_email_file = f.name
                
            test_cmd = f"cat {tmp_email_file} | sendmail -t"
            if run_command(test_cmd, desc="Sende E-Mail"):
                console.print("[bold green]E-Mail gesendet! Bitte Posteingang (und Spam-Ordner) prüfen.[/bold green]")
            else:
                console.print("[bold red]Fehler beim Senden. Bitte Serverdaten prüfen.[/bold red]")
                
            run_command(f"rm {tmp_email_file}", desc="Entferne temporäre E-Mail Datei", check=False)
        except Exception as e:
            console.print(f"[bold red]Fehler beim Erstellen der Test-E-Mail: {e}[/bold red]")


# ---------------------------------------------------------------------------
# Docker Compose Update Cronjobs
# ---------------------------------------------------------------------------

DVM_COMPOSE_UPDATE_SCRIPT = "/usr/local/bin/dvm-update-compose.sh"


def _compose_log_file() -> str:
    """Wählt einen Log-Pfad, der vom aktuellen User beschreibbar ist."""
    import getpass
    user = getpass.getuser()
    if user == "root":
        return "/var/log/dvm_compose_update.log"
    return f"/home/{user}/dvm_compose_update.log"


def _ensure_compose_update_script(log_file: str) -> bool:
    """
    Schreibt/aktualisiert das Helfer-Skript unter DVM_COMPOSE_UPDATE_SCRIPT.
    Idempotent: wird bei jedem Aufruf überschrieben, damit Verbesserungen automatisch verteilt werden.
    """
    import tempfile as _tempfile

    script_template = r"""#!/bin/bash
# Managed by dvm CLI - do not edit manually.
# Aktualisiert einen Docker Compose Stack: pull + up -d --remove-orphans + image prune.

export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

COMPOSE_FILE="$1"
LOG_FILE="${DVM_COMPOSE_UPDATE_LOG:-__LOG_FILE__}"

if [ -z "$COMPOSE_FILE" ]; then
    echo "$(date) - Fehler: Kein Pfad zur docker-compose.yml angegeben." >> "$LOG_FILE"
    exit 1
fi

if [ ! -f "$COMPOSE_FILE" ]; then
    echo "$(date) - Fehler: $COMPOSE_FILE nicht gefunden!" >> "$LOG_FILE"
    exit 1
fi

if docker compose version >/dev/null 2>&1; then
    COMPOSE="docker compose"
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE="docker-compose"
else
    echo "$(date) - Fehler: Weder 'docker compose' noch 'docker-compose' verfügbar." >> "$LOG_FILE"
    exit 1
fi

echo "--- Update für $COMPOSE_FILE gestartet am $(date) ---" >> "$LOG_FILE"
cd "$(dirname "$COMPOSE_FILE")" || { echo "$(date) - cd fehlgeschlagen" >> "$LOG_FILE"; exit 1; }
$COMPOSE pull >> "$LOG_FILE" 2>&1
$COMPOSE up -d --remove-orphans >> "$LOG_FILE" 2>&1
docker image prune -f >> "$LOG_FILE" 2>&1
echo "--- Update für $COMPOSE_FILE abgeschlossen am $(date) ---" >> "$LOG_FILE"
"""
    script = script_template.replace("__LOG_FILE__", log_file)

    try:
        with _tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
            f.write(script)
            tmp = f.name
        if not run_command(f"sudo mv {tmp} {DVM_COMPOSE_UPDATE_SCRIPT}", desc="Installiere/Aktualisiere Update-Skript"):
            return False
        if not run_command(f"sudo chmod 755 {DVM_COMPOSE_UPDATE_SCRIPT}", desc="Setze Ausführungsrechte"):
            return False
        # Log-Datei anlegen und für alle beschreibbar machen (analog zum msmtp Muster)
        run_command(f"sudo touch {log_file}", desc=f"Erstelle Log-Datei ({log_file})", check=False)
        run_command(f"sudo chmod 666 {log_file}", desc="Setze Rechte für Log-Datei", check=False)
        return True
    except Exception as e:
        console.print(f"[bold red]Fehler beim Schreiben des Update-Skripts: {e}[/bold red]")
        return False


def _ask_cron_schedule(default_expr: str = "0 3 * * 0") -> str:
    """
    Interaktive Auswahl eines Cron-Zeitplans. Liefert einen Ausdruck 'M H DoM Mon DoW'
    oder einen leeren String bei Abbruch.
    """
    import questionary

    preset = questionary.select(
        "Wie oft soll das Update ausgeführt werden?",
        choices=[
            "Täglich",
            "Wöchentlich",
            "Monatlich",
            "Eigener Cron-Ausdruck",
            "Abbrechen",
        ]
    ).ask()
    if not preset or preset == "Abbrechen":
        return ""

    if preset == "Eigener Cron-Ausdruck":
        expr = questionary.text(
            "Cron-Ausdruck ('M H DoM Mon DoW', z.B. '0 3 * * 0' = Sonntag 03:00):",
            default=default_expr,
        ).ask()
        expr = (expr or "").strip()
        if not expr or len(expr.split()) != 5:
            console.print("[red]Ungültiger Cron-Ausdruck (5 Felder erwartet).[/red]")
            return ""
        return expr

    hour_str = questionary.text("Stunde (0-23):", default="3").ask()
    minute_str = questionary.text("Minute (0-59):", default="0").ask()
    try:
        hour = int(hour_str)
        minute = int(minute_str)
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError
    except (TypeError, ValueError):
        console.print("[red]Ungültige Uhrzeit.[/red]")
        return ""

    if preset == "Täglich":
        return f"{minute} {hour} * * *"

    if preset == "Wöchentlich":
        dow = questionary.select(
            "Wochentag:",
            choices=[
                questionary.Choice("Montag", value="1"),
                questionary.Choice("Dienstag", value="2"),
                questionary.Choice("Mittwoch", value="3"),
                questionary.Choice("Donnerstag", value="4"),
                questionary.Choice("Freitag", value="5"),
                questionary.Choice("Samstag", value="6"),
                questionary.Choice("Sonntag", value="0"),
            ]
        ).ask()
        if dow is None:
            return ""
        return f"{minute} {hour} * * {dow}"

    if preset == "Monatlich":
        dom_str = questionary.text("Tag im Monat (1-31):", default="1").ask()
        try:
            dom = int(dom_str)
            if not (1 <= dom <= 31):
                raise ValueError
        except (TypeError, ValueError):
            console.print("[red]Ungültiger Tag im Monat.[/red]")
            return ""
        return f"{minute} {hour} {dom} * *"

    return ""


def _select_compose_file() -> str:
    """
    Interaktive Auswahl einer docker-compose.yml.
    Sucht Unterordner unterhalb von DVM_BASE_PATH und erlaubt zusätzlich einen eigenen Pfad.
    Liefert einen absoluten Pfad oder einen leeren String bei Abbruch/Fehler.
    """
    import questionary

    candidate_names = ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")
    candidates = []
    if os.path.isdir(DVM_BASE_PATH):
        try:
            for entry in sorted(os.listdir(DVM_BASE_PATH)):
                sub = os.path.join(DVM_BASE_PATH, entry)
                if not os.path.isdir(sub):
                    continue
                for name in candidate_names:
                    p = os.path.join(sub, name)
                    if os.path.isfile(p):
                        candidates.append(p)
                        break
        except Exception as e:
            console.print(f"[yellow]Konnte {DVM_BASE_PATH} nicht scannen: {e}[/yellow]")

    choices = [questionary.Choice(p, value=p) for p in candidates]
    choices.append(questionary.Choice("Eigenen Pfad eingeben...", value="__custom__"))
    choices.append(questionary.Choice("Abbrechen", value=None))

    selected = questionary.select(
        f"Wähle die docker-compose.yml (durchsucht: {DVM_BASE_PATH}):",
        choices=choices,
    ).ask()
    if not selected:
        return ""

    if selected == "__custom__":
        entered = questionary.text(
            "Absoluter Pfad zur docker-compose.yml:",
            default=f"{DVM_BASE_PATH.rstrip('/')}/",
        ).ask()
        selected = (entered or "").strip()
        if not selected:
            return ""

    if not os.path.isabs(selected):
        console.print("[red]Bitte einen absoluten Pfad angeben.[/red]")
        return ""
    if not os.path.isfile(selected):
        console.print(f"[bold red]Datei nicht gefunden: {selected}[/bold red]")
        return ""
    return selected


def _read_crontab_lines() -> list:
    """Liest die aktuelle User-Crontab. Leere Liste, falls keine vorhanden."""
    result = subprocess.run("crontab -l", shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        return []
    return result.stdout.splitlines()


def _write_crontab_lines(lines: list) -> bool:
    """Schreibt die übergebenen Zeilen als neue User-Crontab."""
    content = "\n".join(lines).rstrip() + "\n"
    write = subprocess.run(
        "crontab -", input=content, shell=True, text=True, capture_output=True
    )
    if write.returncode != 0:
        console.print(f"[bold red]Fehler beim Schreiben der Crontab: {write.stderr}[/bold red]")
        return False
    return True


def _parse_compose_cron_entries(lines: list) -> list:
    """
    Parst eine Crontab und liefert eine Liste dvm-verwalteter Compose-Update-Einträge.
    Jeder Eintrag: {'idx': int, 'schedule': str, 'compose_file': str, 'line': str}
    """
    import re as _re

    entries = []
    script_re = _re.escape(DVM_COMPOSE_UPDATE_SCRIPT)
    quoted = _re.compile(rf'{script_re}\s+"([^"]+)"')
    unquoted = _re.compile(rf'{script_re}\s+(\S+)')

    for idx, line in enumerate(lines):
        if DVM_COMPOSE_UPDATE_SCRIPT not in line:
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split(None, 5)
        if len(parts) < 6:
            continue
        schedule = " ".join(parts[:5])
        command = parts[5]
        m = quoted.search(command) or unquoted.search(command)
        compose_file = m.group(1) if m else "?"
        entries.append({
            "idx": idx,
            "schedule": schedule,
            "compose_file": compose_file,
            "line": line,
        })
    return entries


@app.command("compose")
def configure_compose_cron():
    """
    Richtet einen Cronjob für automatische Docker Compose Updates ein
    (docker compose pull + up -d --remove-orphans + image prune).
    """
    import questionary
    import shutil

    console.print("[bold blue]Docker Compose Update Cronjob einrichten[/bold blue]")

    if not shutil.which("docker"):
        console.print("[bold red]Docker nicht gefunden. Bitte zuerst Docker installieren.[/bold red]")
        raise typer.Exit(code=1)

    compose_file = _select_compose_file()
    if not compose_file:
        console.print("[yellow]Abgebrochen.[/yellow]")
        raise typer.Exit()

    schedule = _ask_cron_schedule()
    if not schedule:
        console.print("[yellow]Abgebrochen.[/yellow]")
        raise typer.Exit()

    log_file = _compose_log_file()
    if not _ensure_compose_update_script(log_file):
        raise typer.Exit(code=1)

    cron_cmd = f'{DVM_COMPOSE_UPDATE_SCRIPT} "{compose_file}"'
    job = f"{schedule} {cron_cmd}"

    lines = _read_crontab_lines()
    marker = f'{DVM_COMPOSE_UPDATE_SCRIPT} "{compose_file}"'
    existing = [line for line in lines if marker in line]

    if existing:
        console.print("[yellow]Für diesen Compose-Pfad existiert bereits ein Cronjob:[/yellow]")
        for e in existing:
            console.print(f"  {e}")
        if not questionary.confirm("Alten Eintrag ersetzen?", default=True).ask():
            console.print("[yellow]Abgebrochen.[/yellow]")
            raise typer.Exit()
        lines = [line for line in lines if marker not in line]

    lines.append(job)

    console.print(f"\n[cyan]Neuer Cronjob:[/cyan] {job}")
    console.print(f"[dim]Log-Datei: {log_file}[/dim]")

    if _write_crontab_lines(lines):
        console.print("[bold green]Cronjob erfolgreich eingerichtet![/bold green]")
    else:
        raise typer.Exit(code=1)


@app.command("compose-list")
def manage_compose_cron():
    """
    Zeigt bestehende Docker Compose Update-Cronjobs und ermöglicht Bearbeiten oder Entfernen.
    """
    import questionary
    from rich.table import Table

    console.print("[bold blue]Docker Compose Update Cronjobs[/bold blue]")

    lines = _read_crontab_lines()
    entries = _parse_compose_cron_entries(lines)

    if not entries:
        console.print("[yellow]Keine dvm-verwalteten Compose-Update-Cronjobs gefunden.[/yellow]")
        console.print(f"[dim]Mit 'dvm update compose' kannst du einen neuen anlegen.[/dim]")
        raise typer.Exit()

    table = Table(title="Aktive Compose-Update-Cronjobs", show_header=True, header_style="bold magenta")
    table.add_column("#", style="dim", width=4)
    table.add_column("Zeitplan", style="cyan")
    table.add_column("Compose-Datei", style="white")
    for i, e in enumerate(entries, 1):
        table.add_row(str(i), e["schedule"], e["compose_file"])
    console.print(table)

    action = questionary.select(
        "Was möchtest du tun?",
        choices=[
            "Nichts ändern",
            "Zeitplan eines Eintrags ändern",
            "Eintrag entfernen",
            "Alle Einträge entfernen",
        ]
    ).ask()

    if not action or action == "Nichts ändern":
        return

    if action == "Alle Einträge entfernen":
        if not questionary.confirm(
            f"Wirklich alle {len(entries)} Einträge entfernen?", default=False
        ).ask():
            console.print("[yellow]Abgebrochen.[/yellow]")
            return
        indices_to_remove = {e["idx"] for e in entries}
        new_lines = [line for i, line in enumerate(lines) if i not in indices_to_remove]
        if _write_crontab_lines(new_lines):
            console.print("[bold green]Alle Compose-Update-Cronjobs entfernt.[/bold green]")
        return

    entry_choice = questionary.select(
        "Welchen Eintrag?",
        choices=[
            questionary.Choice(
                f"#{i}: {e['schedule']}  {e['compose_file']}", value=e
            )
            for i, e in enumerate(entries, 1)
        ],
    ).ask()
    if not entry_choice:
        return

    if action == "Eintrag entfernen":
        if not questionary.confirm(
            f"Eintrag für {entry_choice['compose_file']} entfernen?", default=True
        ).ask():
            console.print("[yellow]Abgebrochen.[/yellow]")
            return
        new_lines = [line for i, line in enumerate(lines) if i != entry_choice["idx"]]
        if _write_crontab_lines(new_lines):
            console.print("[bold green]Eintrag entfernt.[/bold green]")
        return

    if action == "Zeitplan eines Eintrags ändern":
        console.print(f"[dim]Aktueller Zeitplan: {entry_choice['schedule']}[/dim]")
        new_schedule = _ask_cron_schedule(default_expr=entry_choice["schedule"])
        if not new_schedule:
            console.print("[yellow]Abgebrochen.[/yellow]")
            return
        old_line = entry_choice["line"]
        parts = old_line.strip().split(None, 5)
        if len(parts) < 6:
            console.print("[red]Konnte den bestehenden Eintrag nicht parsen.[/red]")
            return
        new_line = f"{new_schedule} {parts[5]}"
        new_lines = list(lines)
        new_lines[entry_choice["idx"]] = new_line
        if _write_crontab_lines(new_lines):
            console.print(f"[bold green]Zeitplan aktualisiert:[/bold green] {new_line}")
        return
