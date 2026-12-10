"""Verwaltung der dvm Shell-Aliase (bash/zsh).

Der Alias-Code selbst liegt unter ``shell/dvm_aliases.sh`` im Git-Repo und wird
beim Shell-Start gesourct. Systemweit steht in ``/etc/bash.bashrc`` bzw.
``/etc/zsh/zshrc`` nur ein kleiner Block, der die Datei über
``/etc/dvm/repo_path`` findet. Dadurch aktualisiert ``dvm update self`` die
Aliase automatisch mit. Ohne Root-/sudo-Rechte wird der Block ersatzweise in
``~/.bashrc``/``~/.zshrc`` eingetragen.
"""

import os
import pwd
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import typer
from rich.table import Table

from dockervm_cli.utils import console

BLOCK_START = "# >>> dvm aliases >>>"
BLOCK_END = "# <<< dvm aliases <<<"

SYSTEM_BASHRC = Path("/etc/bash.bashrc")
SYSTEM_ZSH_DIR = Path("/etc/zsh")
SYSTEM_MARKER = Path("/etc/dvm/aliases_disabled")

ALIAS_BLOCK = (
    BLOCK_START + "\n"
    "# Verwaltet von dvm (dvm shell aliases-remove zum Entfernen)\n"
    'if [ -z "${DVM_NO_ALIASES-}" ] && [ -r /etc/dvm/repo_path ]; then\n'
    '    _dvm_alias_file="$(cat /etc/dvm/repo_path)/shell/dvm_aliases.sh"\n'
    '    [ -f "$_dvm_alias_file" ] && . "$_dvm_alias_file"\n'
    "    unset _dvm_alias_file\n"
    "fi\n"
    + BLOCK_END + "\n"
)

# Die Alias-Liste wird aus den "#@"-Metadatenzeilen in shell/dvm_aliases.sh
# gelesen (einzige Quelle, siehe load_aliases()).

app = typer.Typer(help="Shell-Aliase (bash/zsh) verwalten")


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------

def real_user_home() -> str:
    """Home-Verzeichnis des echten Benutzers (auch bei Aufruf via sudo)."""
    user = os.environ.get("SUDO_USER")
    if user and user != "root":
        try:
            return pwd.getpwnam(user).pw_dir
        except KeyError:
            pass
    return os.path.expanduser("~")


def _sudo_ids() -> Optional[tuple[int, int]]:
    user = os.environ.get("SUDO_USER")
    if not user or user == "root":
        return None
    try:
        entry = pwd.getpwnam(user)
    except KeyError:
        return None
    return entry.pw_uid, entry.pw_gid


def _chown_back(path: Path) -> None:
    ids = _sudo_ids()
    if not ids:
        return
    try:
        os.chown(str(path), ids[0], ids[1])
    except OSError:
        pass


def _marker_path() -> Path:
    return Path(real_user_home()) / ".config" / "dvm" / "aliases_disabled"


def _rc_targets() -> list[Path]:
    """rc-Dateien, in die der Block gehört (.bashrc immer, .zshrc bedingt)."""
    home = Path(real_user_home())
    targets = [home / ".bashrc"]
    zshrc = home / ".zshrc"
    if zshrc.exists() or shutil.which("zsh"):
        targets.append(zshrc)
    return targets


def _system_targets() -> list[Path]:
    """Systemweite Dateien, in die der Block gehört."""
    targets: list[Path] = []
    if SYSTEM_BASHRC.exists():
        targets.append(SYSTEM_BASHRC)
    if SYSTEM_ZSH_DIR.is_dir():
        targets.append(SYSTEM_ZSH_DIR / "zshrc")
    return targets


def _is_root() -> bool:
    """Eigene Funktion, damit Tests sie patchen können."""
    return os.geteuid() == 0


def _marker_text() -> str:
    return (
        "Von 'dvm shell aliases-remove' erstellt.\n"
        "'dvm shell aliases' richtet die Aliase wieder ein.\n"
    )


def _real_user_name() -> str:
    user = os.environ.get("SUDO_USER")
    if user and user != "root":
        return user
    try:
        return pwd.getpwuid(os.geteuid()).pw_name
    except KeyError:
        return os.environ.get("USER", "Benutzer")


def _write_system_file(path: Path, content: str, interactive: bool) -> bool:
    """Schreibt eine systemweite Datei direkt (root) oder via sudo tee."""
    if _is_root():
        tmp_name: Optional[str] = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                "w", dir=path.parent, delete=False, encoding="utf-8"
            ) as tmp:
                tmp_name = tmp.name
                tmp.write(content)
            os.chmod(tmp_name, 0o644)
            os.replace(tmp_name, path)
            return True
        except OSError:
            if tmp_name is not None:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            return False
    try:
        result = subprocess.run(
            ["sudo"] + ([] if interactive else ["-n"]) + ["tee", str(path)],
            input=content,
            text=True,
            stdout=subprocess.DEVNULL,
            stderr=(None if interactive else subprocess.DEVNULL),
        )
    except (FileNotFoundError, OSError):
        return False
    return result.returncode == 0


def _apply_block(content: str) -> str:
    """Ersetzt einen vorhandenen Block oder hängt ihn an."""
    start = content.find(BLOCK_START)
    if start == -1:
        if not content:
            return ALIAS_BLOCK
        return content + "\n" + ALIAS_BLOCK
    end = content.find(BLOCK_END, start)
    if end == -1:
        # Unvollständiger Block: ab dem Start-Marker neu schreiben
        return content[:start] + ALIAS_BLOCK
    end += len(BLOCK_END)
    if content[end:end + 1] == "\n":
        end += 1
    return content[:start] + ALIAS_BLOCK + content[end:]


def _strip_block(content: str) -> tuple[str, bool]:
    """Entfernt alle dvm-Blöcke. Liefert (neuer Inhalt, wurde_entfernt)."""
    removed = False
    result = content
    while True:
        start = result.find(BLOCK_START)
        if start == -1:
            break
        end = result.find(BLOCK_END, start)
        if end == -1:
            result = result[:start]
            removed = True
            break
        end += len(BLOCK_END)
        if result[end:end + 1] == "\n":
            end += 1
        # Die beim Anhängen eingefügte Leerzeile mit entfernen
        if start >= 1 and result[start - 1] == "\n" and (
            start < 2 or result[start - 2] == "\n"
        ):
            start -= 1
        result = result[:start] + result[end:]
        removed = True
    return result, removed


def _read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError:
        raise


def ensure_alias_block(
    quiet: bool = False, force: bool = False, interactive: bool = False
) -> list[str]:
    """Schreibt/aktualisiert den Alias-Block systemweit (Fallback: Benutzer-rc)."""
    user_marker = _marker_path()
    if SYSTEM_MARKER.exists() or user_marker.exists():
        if not force:
            return []
        try:
            user_marker.unlink()
        except OSError:
            pass
        if _is_root():
            try:
                SYSTEM_MARKER.unlink()
            except OSError:
                pass
        else:
            try:
                subprocess.run(
                    ["sudo"]
                    + ([] if interactive else ["-n"])
                    + ["rm", "-f", str(SYSTEM_MARKER)],
                    stdout=subprocess.DEVNULL,
                    stderr=(None if interactive else subprocess.DEVNULL),
                )
            except (FileNotFoundError, OSError):
                pass

    changed: list[str] = []
    targets = _system_targets()
    system_ok = bool(targets)
    for target in targets:
        try:
            old = _read_text(target)
            if old is None:
                old = ""
            new = _apply_block(old)
            if new == old and target.exists():
                continue
            if _write_system_file(target, new, interactive):
                changed.append(str(target))
            else:
                system_ok = False
        except OSError:
            system_ok = False

    if system_ok:
        return changed

    note = (
        "[yellow]Systemweite Installation nicht möglich (keine Root-/sudo-Rechte) "
        f"– Aliase nur für {_real_user_name()} eingetragen.[/yellow]"
    )
    for target in _rc_targets():
        try:
            old = _read_text(target)
            if old is None:
                old = ""
            new = _apply_block(old)
            if new == old and target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new, encoding="utf-8")
            _chown_back(target)
            changed.append(str(target))
        except OSError as exc:
            if not quiet:
                console.print(f"[yellow]⚠  Konnte {target} nicht anpassen: {exc}[/yellow]")
    if not quiet:
        console.print(note)
    return changed


def _write_system_marker(interactive: bool) -> None:
    try:
        SYSTEM_MARKER.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    _write_system_file(SYSTEM_MARKER, _marker_text(), interactive)


def remove_alias_block(interactive: bool = True) -> list[str]:
    """Entfernt den Block systemweit und aus den rc-Dateien, setzt Opt-out-Marker."""
    changed: list[str] = []

    for target in _system_targets():
        try:
            old = _read_text(target)
            if old is None or BLOCK_START not in old:
                continue
            new, removed = _strip_block(old)
            if not removed:
                continue
            if _write_system_file(target, new, interactive):
                changed.append(str(target))
        except OSError as exc:
            console.print(f"[yellow]⚠  Konnte {target} nicht anpassen: {exc}[/yellow]")

    for target in _rc_targets():
        try:
            old = _read_text(target)
            if old is None or BLOCK_START not in old:
                continue
            new, removed = _strip_block(old)
            if not removed:
                continue
            target.write_text(new, encoding="utf-8")
            _chown_back(target)
            changed.append(str(target))
        except OSError as exc:
            console.print(f"[yellow]⚠  Konnte {target} nicht anpassen: {exc}[/yellow]")

    _write_system_marker(interactive)

    marker = _marker_path()
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(_marker_text(), encoding="utf-8")
        _chown_back(marker)
    except OSError:
        pass
    return changed


def _has_block(path: Path) -> bool:
    try:
        return BLOCK_START in path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False


def auto_ensure_alias_block() -> None:
    """Leise Variante für den CLI-Start: blockt nie und ist billig."""
    try:
        if SYSTEM_MARKER.exists() or _marker_path().exists():
            return
        system_targets = _system_targets()
        if system_targets and all(
            target.exists() and _has_block(target) for target in system_targets
        ):
            return
        if not _is_root():
            user_targets = _rc_targets()
            if user_targets and all(_has_block(target) for target in user_targets):
                return
        changed = ensure_alias_block(quiet=True, interactive=False)
        if changed:
            names = ", ".join(_short_path(f) for f in changed)
            console.print(
                f"[dim]dvm Aliase in {names} eingetragen – neue Shell öffnen oder "
                "'source /etc/bash.bashrc'[/dim]"
            )
    except Exception:
        pass


def _short_path(path: str) -> str:
    home = real_user_home()
    if home and path.startswith(home):
        return "~" + path[len(home):]
    return path


# ---------------------------------------------------------------------------
# Alias-Liste (Quelle: #@-Zeilen in shell/dvm_aliases.sh)
# ---------------------------------------------------------------------------

def alias_file_path() -> Optional[Path]:
    """Pfad zu shell/dvm_aliases.sh (Repo-Pfad, sonst neben dem Paket)."""
    try:
        repo_root = Path(
            Path("/etc/dvm/repo_path").read_text(encoding="utf-8").strip()
        )
    except (OSError, UnicodeDecodeError):
        repo_root = None
    if repo_root is not None:
        candidate = repo_root / "shell" / "dvm_aliases.sh"
        try:
            if candidate.is_file() and os.access(candidate, os.R_OK):
                return candidate
        except OSError:
            pass
    fallback = Path(__file__).resolve().parents[1] / "shell" / "dvm_aliases.sh"
    try:
        if fallback.is_file():
            return fallback
    except OSError:
        pass
    return None


def _split_metadata(text: str) -> list[str]:
    """Splittet eine #@-Zeile an unescapten '|', '\\|' wird zu '|'."""
    fields: list[str] = []
    current: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text) and text[i + 1] == "|":
            current.append("|")
            i += 2
            continue
        if char == "|":
            fields.append("".join(current))
            current = []
            i += 1
            continue
        current.append(char)
        i += 1
    fields.append("".join(current))
    return fields


def load_aliases(path: Optional[Path] = None) -> list[tuple[str, str, str, str]]:
    """Liest (Gruppe, Name, Befehl, Beschreibung) aus den #@-Zeilen."""
    if path is None:
        path = alias_file_path()
    if path is None:
        return []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return []
    entries: list[tuple[str, str, str, str]] = []
    for line in lines:
        if not line.startswith("#@ "):
            continue
        fields = _split_metadata(line[3:])
        if len(fields) != 4:
            continue
        group, name, command, description = fields
        if not group or not name:
            continue
        entries.append((group, name, command, description))
    return entries


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

@app.command("aliases")
def install_aliases(
    quiet: bool = typer.Option(False, "--quiet", help="Nur Fehler ausgeben."),
):
    """Aliase systemweit installieren bzw. aktualisieren."""
    changed = ensure_alias_block(force=True, quiet=quiet, interactive=not quiet)
    if not changed:
        if not quiet:
            console.print("[green]✔  Shell-Aliase sind bereits aktuell.[/green]")
        return
    if not quiet:
        console.print("[green]✔  Shell-Aliase eingetragen:[/green]")
        for path in changed:
            console.print(f"   [cyan]{_short_path(path)}[/cyan]")
        console.print(
            "[dim]Der Block liegt systemweit in /etc/bash.bashrc bzw. "
            "/etc/zsh/zshrc. Aktivieren mit 'source /etc/bash.bashrc' oder durch "
            "Öffnen einer neuen Shell.[/dim]"
        )


@app.command("aliases-remove")
def remove_aliases():
    """Aliase entfernen und automatisches Eintragen deaktivieren."""
    changed = remove_alias_block()
    marker = _marker_path()
    if changed:
        console.print("[green]✔  Shell-Alias-Block entfernt aus:[/green]")
        for path in changed:
            console.print(f"   [cyan]{_short_path(path)}[/cyan]")
    else:
        console.print("[yellow]Kein Alias-Block gefunden – nichts zu entfernen.[/yellow]")
    console.print(
        f"[dim]Opt-out gesetzt: {_short_path(str(marker))} und "
        f"{SYSTEM_MARKER} – mit 'dvm shell aliases' wieder aktivierbar.[/dim]"
    )


@app.command("aliases-list")
def list_aliases():
    """Alle vom Shell-Block definierten Aliase und Funktionen anzeigen."""
    path = alias_file_path()
    if path is None:
        console.print(
            "[yellow]⚠  Alias-Datei shell/dvm_aliases.sh nicht gefunden "
            "(/etc/dvm/repo_path prüfen).[/yellow]"
        )
        return
    entries = load_aliases(path)
    if not entries:
        console.print("[yellow]⚠  Keine Alias-Einträge gefunden.[/yellow]")
        return
    table = Table(
        title="dvm Shell-Aliase",
        show_header=True,
        header_style="bold magenta",
    )
    table.add_column("Gruppe", style="bold", no_wrap=True)
    table.add_column("Name", style="cyan", no_wrap=True)
    table.add_column("Befehl", style="white")
    table.add_column("Beschreibung", style="dim")
    for group, name, command, description in entries:
        table.add_row(group, name, command, description)
    console.print(table)
