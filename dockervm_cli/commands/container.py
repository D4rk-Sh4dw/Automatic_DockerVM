"""Interaktiver Container-Browser (``dvm ps [term]``).

Zeigt alle Container in einer Tabelle, erlaubt die Suche nach Name/Image/
Compose-Projekt und bietet pro Container eine Detailansicht mit Logs,
Statistiken und Compose-Aktionen.
"""

import json
import os
import shlex
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Optional

import typer
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from dockervm_cli.utils import console, print_error

LABEL_PROJECT = "com.docker.compose.project"
LABEL_WORKING_DIR = "com.docker.compose.project.working_dir"
LABEL_CONFIG_FILES = "com.docker.compose.project.config_files"
LABEL_SERVICE = "com.docker.compose.service"

_DOCKER_CMD: Optional[list[str]] = None


# ---------------------------------------------------------------------------
# Docker-Helfer
# ---------------------------------------------------------------------------

def _docker() -> list[str]:
    """Docker-Prefix: ohne sudo, wenn der Benutzer Docker nutzen darf."""
    global _DOCKER_CMD
    if _DOCKER_CMD is None:
        prefix = ["sudo", "docker"]
        try:
            probe = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if probe.returncode == 0:
                prefix = ["docker"]
        except (OSError, subprocess.SubprocessError):
            pass
        _DOCKER_CMD = prefix
    return list(_DOCKER_CMD)


def _run(args: list[str], timeout: Optional[int] = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        _docker() + args,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    try:
        return _run(["version", "--format", "{{.Server.Version}}"], timeout=15).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ---------------------------------------------------------------------------
# Daten laden
# ---------------------------------------------------------------------------

def _label(labels: dict, key: str) -> Optional[str]:
    value = labels.get(key)
    if not value:
        return None
    return value


def _load_containers(include_stopped: bool) -> list[dict]:
    args = ["ps"]
    if include_stopped:
        args.append("-a")
    args += ["--format", "{{json .}}"]
    result = _run(args, timeout=60)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "docker ps ist fehlgeschlagen")

    raw = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            raw.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    details: dict[str, dict] = {}
    ids = [item.get("ID") for item in raw if item.get("ID")]
    if ids:
        inspect_result = _run(["inspect"] + ids, timeout=60)
        if inspect_result.returncode == 0:
            try:
                for info in json.loads(inspect_result.stdout):
                    full_id = info.get("Id", "")
                    details[full_id] = info
                    details[full_id[:12]] = info
            except json.JSONDecodeError:
                pass

    containers = []
    for item in raw:
        cid = item.get("ID", "")
        info = details.get(cid, {})
        labels = (info.get("Config", {}) or {}).get("Labels", {}) or {}
        containers.append({
            "id": cid,
            "name": (info.get("Name") or item.get("Names") or "").lstrip("/"),
            "image": item.get("Image", ""),
            "state": (info.get("State", {}) or {}).get("Status") or item.get("State", ""),
            "status": item.get("Status", ""),
            "ports": item.get("Ports", ""),
            "running_for": item.get("RunningFor", ""),
            "inspect": info,
            "labels": labels,
            "project": _label(labels, LABEL_PROJECT),
            "working_dir": _label(labels, LABEL_WORKING_DIR),
            "config_files": _label(labels, LABEL_CONFIG_FILES),
            "service": _label(labels, LABEL_SERVICE),
            "stats": None,
        })

    running_ids = [c["id"] for c in containers if c["state"] == "running"]
    if running_ids:
        stats_result = _run(
            ["stats", "--no-stream", "--format", "{{json .}}"] + running_ids,
            timeout=120,
        )
        if stats_result.returncode == 0:
            stats: dict[str, dict] = {}
            for line in stats_result.stdout.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                stats[entry.get("ID", "")] = entry
                stats[entry.get("ID", "")[:12]] = entry
                stats[entry.get("Name", "")] = entry
            for container in containers:
                if not container["id"]:
                    continue
                container["stats"] = (
                    stats.get(container["id"]) or stats.get(container["name"])
                )
    return containers


def _filter_containers(containers: list[dict], term: Optional[str]) -> list[dict]:
    if not term:
        return containers
    needle = term.lower()
    matches = []
    for container in containers:
        haystack = " ".join(
            str(part or "")
            for part in (container["name"], container["image"], container["project"])
        ).lower()
        if needle in haystack:
            matches.append(container)
    return matches


# ---------------------------------------------------------------------------
# Darstellung
# ---------------------------------------------------------------------------

def _truncate(value: str, width: int) -> str:
    value = (value or "").replace("\n", " ").strip()
    if len(value) <= width:
        return value
    return value[: max(width - 1, 0)] + "…"


def _short_ports(ports: str) -> str:
    if not ports:
        return "-"
    entries = []
    for part in ports.split(","):
        part = part.strip()
        if not part:
            continue
        # ":8080->80/tcp" Duplikate (IPv4/IPv6) zusammenfassen
        key = part.split(":")[-1] if "->" in part else part
        if key in entries:
            continue
        entries.append(key)
    joined = ", ".join(entries)
    return _truncate(joined, 34) if joined else "-"


def _status_text(container: dict) -> str:
    state = (container["state"] or "").lower()
    status = (container["status"] or "").lower()
    health = _health(container)
    if health:
        status = f"{status} ({health})"
    if "restarting" in state or health == "unhealthy":
        text = state or status
        return f"[yellow]{text}[/yellow]"
    if state == "running":
        return f"[green]{state or status}[/green]"
    if state in ("exited", "dead", "removing"):
        return f"[red]{state or status}[/red]"
    return f"[yellow]{state or status}[/yellow]"


def _health(container: dict) -> Optional[str]:
    state = (container["inspect"] or {}).get("State", {}) or {}
    health = (state.get("Health") or {}).get("Status")
    return health


def _cpu(container: dict) -> str:
    stats = container.get("stats") or {}
    return stats.get("CPUPerc") or "-"


def _ram(container: dict) -> str:
    stats = container.get("stats") or {}
    usage = stats.get("MemUsage")
    perc = stats.get("MemPerc")
    if not usage:
        return "-"
    if perc:
        return f"{_truncate(usage, 18)} / {perc}"
    return _truncate(usage, 24)


def _overview_table(containers: list[dict]) -> Table:
    table = Table(
        title=f"Container ({len(containers)})",
        show_header=True,
        header_style="bold magenta",
        expand=True,
    )
    table.add_column("#", style="dim", justify="right", width=3)
    table.add_column("Name", style="cyan", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Image", style="white")
    table.add_column("CPU %", justify="right", no_wrap=True)
    table.add_column("RAM", no_wrap=True)
    table.add_column("Ports", style="dim")
    table.add_column("Compose-Projekt", style="green")
    table.add_column("Compose-Pfad", style="dim")
    for idx, container in enumerate(containers, start=1):
        table.add_row(
            str(idx),
            _truncate(container["name"], 24),
            _status_text(container),
            _truncate(container["image"], 28),
            _cpu(container),
            _ram(container),
            _short_ports(container["ports"]),
            _truncate(container["project"] or "-", 18),
            _truncate(container["working_dir"] or "-", 30),
        )
    return table


def _human_duration(started_at: str) -> str:
    if not started_at:
        return "-"
    cleaned = started_at.split(".")[0]
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1]
    try:
        start = datetime.fromisoformat(cleaned).replace(tzinfo=timezone.utc)
    except ValueError:
        return started_at
    delta = datetime.now(timezone.utc) - start
    seconds = int(delta.total_seconds())
    if seconds < 0:
        return started_at
    days, rest = divmod(seconds, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    return f"{minutes}m"


def _detail_rows(container: dict) -> list[tuple[str, str]]:
    info = container["inspect"] or {}
    state = info.get("State", {}) or {}
    host_config = info.get("HostConfig", {}) or {}
    config = info.get("Config", {}) or {}

    ports = []
    for container_port, bindings in (info.get("NetworkSettings", {}) or {}).get("Ports", {}).items():
        if not bindings:
            ports.append(container_port)
            continue
        for binding in bindings:
            host_ip = binding.get("HostIp") or "0.0.0.0"
            ports.append(f"{host_ip}:{binding.get('HostPort')}->{container_port}")
    ports_text = ", ".join(ports) if ports else _short_ports(container["ports"])

    networks = []
    for name, net in (info.get("NetworkSettings", {}) or {}).get("Networks", {}).items():
        networks.append(f"{name} ({net.get('IPAddress') or '-'})")
    networks_text = ", ".join(networks) if networks else "-"

    mounts = []
    for mount in info.get("Mounts", []) or []:
        source = mount.get("Source") or mount.get("Name") or "-"
        mounts.append(f"{source} → {mount.get('Destination')}")
    mounts_text = "\n".join(mounts) if mounts else "-"

    stats = container.get("stats") or {}
    health = _health(container)
    started = state.get("StartedAt") or ""
    rows = [
        ("Name", container["name"]),
        ("ID", (container["id"] or "")[:12]),
        ("Image", container["image"]),
        ("Status", container["status"] or container["state"]),
        ("Gestartet", f"{started or '-'} (seit {_human_duration(started) or container['running_for'] or '-'})"),
        ("Restart-Anzahl", str(info.get("RestartCount", "-"))),
        ("Health", health or "-"),
        ("Restart-Policy", host_config.get("RestartPolicy", {}).get("Name") or "-"),
        ("Ports", ports_text),
        ("Netzwerke", networks_text),
        ("Mounts", mounts_text),
        ("Compose-Projekt", container["project"] or "-"),
        ("Compose-Verzeichnis", container["working_dir"] or "-"),
        ("Compose-Datei(en)", container["config_files"] or "-"),
        ("Compose-Service", container["service"] or "-"),
        ("CPU", stats.get("CPUPerc") or "-"),
        ("RAM", stats.get("MemUsage") or "-"),
        ("NET I/O", stats.get("NetIO") or "-"),
        ("BLOCK I/O", stats.get("BlockIO") or "-"),
        ("PIDs", stats.get("PIDs") or "-"),
        ("Command", " ".join(config.get("Cmd") or []) or "-"),
    ]
    return rows


def _show_detail(container: dict) -> None:
    table = Table(show_header=False, box=None, padding=(0, 1), expand=False)
    table.add_column("Feld", style="bold cyan", no_wrap=True)
    table.add_column("Wert", style="white")
    for key, value in _detail_rows(container):
        table.add_row(key, str(value))
    console.print(Panel(table, title=f"[bold]{container['name']}[/bold]", expand=False))

    logs = _run(["logs", "--tail", "15", container["id"]], timeout=60)
    text = (logs.stdout or "") + (logs.stderr or "")
    lines = text.rstrip().splitlines()[-15:]
    console.print("[bold]Letzte Logzeilen[/bold]")
    if lines:
        for line in lines:
            console.print(f"[dim]{line}[/dim]", highlight=False, soft_wrap=True)
    else:
        console.print("[dim]Keine Logzeilen vorhanden.[/dim]")


# ---------------------------------------------------------------------------
# Aktionen
# ---------------------------------------------------------------------------

def _show_logs(container: dict, tail: int = 200) -> None:
    result = _run(["logs", "--tail", str(tail), container["id"]], timeout=120)
    text = (result.stdout or "") + (result.stderr or "")
    if shutil.which("less"):
        try:
            subprocess.run(["less", "-R", "+G"], input=text, text=True)
            return
        except (OSError, subprocess.SubprocessError):
            pass
    console.print(text, highlight=False)


def _follow_logs(container: dict) -> None:
    console.print("[dim]Strg+C beendet die Log-Ansicht.[/dim]")
    try:
        subprocess.run(_docker() + ["logs", "-f", "--tail", "50", container["id"]])
    except KeyboardInterrupt:
        pass
    except (OSError, subprocess.SubprocessError) as exc:
        print_error(f"Logs konnten nicht verfolgt werden: {exc}")


def _open_shell(container: dict) -> None:
    if not container["id"]:
        print_error("Container-ID unbekannt.")
        return
    shell = "bash"
    probe = _run(["exec", container["id"], "which", "bash"], timeout=30)
    if probe.returncode != 0:
        shell = "sh"
    try:
        subprocess.run(_docker() + ["exec", "-it", container["id"], shell])
    except (OSError, subprocess.SubprocessError) as exc:
        print_error(f"Shell konnte nicht geöffnet werden: {exc}")


def _simple_action(container: dict, args: list[str], label: str) -> None:
    result = _run(args + [container["id"]], timeout=180)
    if result.returncode == 0:
        console.print(f"[green]✔  {label} ausgeführt.[/green]")
    else:
        print_error(f"{label} fehlgeschlagen: {result.stderr.strip() or result.returncode}")


def _first_config_file(container: dict) -> Optional[str]:
    files = container.get("config_files") or ""
    parts = [part.strip() for part in files.split(",") if part.strip()]
    return parts[0] if parts else None


def _compose_prefix(container: dict) -> Optional[list[str]]:
    config_file = _first_config_file(container)
    working_dir = container.get("working_dir")
    if not config_file or not working_dir:
        return None
    return _docker() + [
        "compose", "-f", config_file, "--project-directory", working_dir,
    ]


def _compose_available(container: dict) -> bool:
    working_dir = container.get("working_dir")
    return bool(
        _first_config_file(container)
        and working_dir
        and os.path.isdir(working_dir)
    )


def _run_compose(container: dict, args: list[str], label: str) -> None:
    prefix = _compose_prefix(container)
    if not prefix:
        print_error("Compose-Informationen fehlen für diesen Container.")
        return
    console.print(f"[dim]{' '.join(prefix + args)}[/dim]")
    try:
        subprocess.run(prefix + args)
    except (OSError, subprocess.SubprocessError) as exc:
        print_error(f"{label} fehlgeschlagen: {exc}")


def _show_compose_file(container: dict) -> None:
    config_file = _first_config_file(container)
    if not config_file:
        print_error("Keine Compose-Datei bekannt.")
        return
    try:
        content = _read_file(config_file)
    except OSError as exc:
        print_error(f"Compose-Datei nicht lesbar: {exc}")
        return
    console.print(Syntax(content, "yaml", line_numbers=True))


def _read_file(path: str) -> str:
    if os.access(path, os.R_OK):
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    result = subprocess.run(
        ["sudo", "cat", path], capture_output=True, text=True, timeout=60
    )
    if result.returncode != 0:
        raise OSError(result.stderr.strip() or "Zugriff verweigert")
    return result.stdout


def _edit_compose_file(container: dict) -> None:
    config_file = _first_config_file(container)
    if not config_file:
        print_error("Keine Compose-Datei bekannt.")
        return
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL") or "nano"
    editor_args = shlex.split(editor) or ["nano"]
    if not shutil.which(editor_args[0]):
        print_error(f"Editor '{editor_args[0]}' nicht gefunden.")
        return
    if os.access(config_file, os.W_OK):
        cmd = editor_args + [config_file]
    else:
        cmd = ["sudo"] + editor_args + [config_file]
    try:
        subprocess.run(cmd)
    except (OSError, subprocess.SubprocessError) as exc:
        print_error(f"Editor konnte nicht gestartet werden: {exc}")


def _show_inspect(container: dict) -> None:
    text = json.dumps(container["inspect"] or {}, indent=2, ensure_ascii=False)
    if shutil.which("less"):
        try:
            subprocess.run(["less", "-R"], input=text, text=True)
            return
        except (OSError, subprocess.SubprocessError):
            pass
    console.print(Syntax(text, "json", line_numbers=False), soft_wrap=False)


def _ask_select(message: str, choices: list):
    """questionary.select, robust gegen Abbruch/EOF (z.B. ohne TTY)."""
    import questionary

    try:
        return questionary.select(message, choices=choices).ask()
    except (KeyboardInterrupt, EOFError):
        return None
    except Exception:
        return None


def _ask_confirm(message: str) -> bool:
    import questionary

    try:
        return bool(questionary.confirm(message, default=False).ask())
    except (KeyboardInterrupt, EOFError):
        return False
    except Exception:
        return False


def _detail_menu(container: dict, multiple: bool) -> str:
    """Aktionsmenü der Detailansicht. Liefert 'back', 'refresh' oder 'exit'."""
    running = (container["state"] or "").lower() == "running"
    choices = [
        "Logs anzeigen (letzte 200 Zeilen)",
        "Logs live verfolgen (Strg+C zum Beenden)",
        "Shell im Container öffnen",
        "Neustarten",
    ]
    if running:
        choices.append("Stoppen")
    else:
        choices.append("Starten")

    compose = _compose_available(container)
    if compose:
        choices += [
            "Compose-Stack aktualisieren (pull + up -d)",
            "Compose-Stack neu erstellen (up -d --force-recreate)",
            "Compose-Stack stoppen (down)",
            "docker-compose.yml anzeigen",
            "docker-compose.yml bearbeiten",
            "In Compose-Verzeichnis wechseln",
        ]
    choices.append("Inspect (JSON)")
    choices.append("Aktualisieren")
    if multiple:
        choices.append("← Zurück zur Liste")
    choices.append("Beenden")

    action = _ask_select("Aktion wählen:", choices)
    if action is None:
        return "back" if multiple else "exit"

    if action.startswith("Logs anzeigen"):
        _show_logs(container)
    elif action.startswith("Logs live"):
        _follow_logs(container)
    elif action.startswith("Shell im Container"):
        _open_shell(container)
    elif action == "Neustarten":
        _simple_action(container, ["restart"], "Neustart")
        return "refresh"
    elif action == "Stoppen":
        if _ask_confirm(
            f"Container '{container['name']}' wirklich stoppen?"
        ):
            _simple_action(container, ["stop"], "Stoppen")
            return "refresh"
    elif action == "Starten":
        _simple_action(container, ["start"], "Starten")
        return "refresh"
    elif action.startswith("Compose-Stack aktualisieren"):
        _run_compose(container, ["pull"], "Compose pull")
        _run_compose(container, ["up", "-d"], "Compose up")
        return "refresh"
    elif action.startswith("Compose-Stack neu erstellen"):
        _run_compose(container, ["up", "-d", "--force-recreate"], "Compose recreate")
        return "refresh"
    elif action.startswith("Compose-Stack stoppen"):
        if _ask_confirm(
            f"Compose-Stack '{container['project']}' wirklich stoppen (down)?"
        ):
            _run_compose(container, ["down"], "Compose down")
            return "back" if multiple else "exit"
    elif action.startswith("docker-compose.yml anzeigen"):
        _show_compose_file(container)
    elif action.startswith("docker-compose.yml bearbeiten"):
        _edit_compose_file(container)
        return "refresh"
    elif action.startswith("In Compose-Verzeichnis"):
        working_dir = container.get("working_dir") or "-"
        console.print(f"[bold]cd {working_dir}[/bold]")
        console.print(
            "[dim]Die Eltern-Shell kann nicht gewechselt werden. Alternativ: "
            f"'dcdir {container['name']}'[/dim]"
        )
    elif action == "Inspect (JSON)":
        _show_inspect(container)
    elif action == "Aktualisieren":
        return "refresh"
    elif action.startswith("← Zurück"):
        return "back"
    elif action == "Beenden":
        return "exit"
    return "continue"


def _select_container(containers: list[dict]) -> Optional[dict]:
    import questionary

    choices = [
        questionary.Choice(
            title=f"{c['name']}  [{c['state'] or '?'}]  {_truncate(c['image'], 30)}",
            value=idx,
        )
        for idx, c in enumerate(containers)
    ]
    choices.append(questionary.Separator())
    choices.append(questionary.Choice(title="Beenden", value="__exit__"))
    selection = _ask_select("Container wählen:", choices)
    if selection is None or selection == "__exit__":
        return None
    return containers[selection]


# ---------------------------------------------------------------------------
# Befehl
# ---------------------------------------------------------------------------

def ps_command(term: Optional[str] = None, all_containers: bool = True) -> None:
    """Interaktiver Container-Browser."""
    if not _docker_available():
        print_error(
            "Docker ist nicht erreichbar. Ist Docker installiert und läuft der Daemon?"
        )
        raise typer.Exit(code=1)

    state = {"include_stopped": all_containers}
    try:
        containers = _load_containers(state["include_stopped"])
    except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
        print_error(f"Container konnten nicht geladen werden: {exc}")
        raise typer.Exit(code=1)

    while True:
        matches = _filter_containers(containers, term)
        if not matches:
            if term:
                console.print(
                    f"[yellow]Kein Container gefunden für '{term}'.[/yellow]"
                )
            else:
                console.print("[yellow]Keine Container vorhanden.[/yellow]")
            return

        console.print(_overview_table(matches))

        if len(matches) == 1:
            current = matches[0]
        else:
            current = _select_container(matches)
            if current is None:
                return

        exit_all = False
        while True:
            # Detaildaten immer frisch holen
            fresh = _filter_containers(
                _load_containers(state["include_stopped"]), None
            )
            for item in fresh:
                if item["id"] == current["id"]:
                    current = item
                    break
            _show_detail(current)
            try:
                result = _detail_menu(current, multiple=len(matches) > 1)
            except KeyboardInterrupt:
                return
            if result == "exit":
                exit_all = True
                break
            if result == "back":
                break
        if exit_all:
            return
        # Zurück zur Liste: Daten neu laden
        try:
            containers = _load_containers(state["include_stopped"])
        except (RuntimeError, OSError, subprocess.SubprocessError):
            return
