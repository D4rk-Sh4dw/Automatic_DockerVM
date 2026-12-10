# Managed by dvm - do not edit, changes are overwritten by 'dvm update self'.
# Put own aliases in ~/.dvm_aliases.local
#
# Diese Datei wird von ~/.bashrc bzw. ~/.zshrc gesourct (Block "dvm aliases").
# Sie ist POSIX-kompatibel und definiert nur in interaktiven Shells etwas.
#
# Einzige Quelle der Alias-Uebersicht sind die Metadatenzeilen
#   #@ <Gruppe>|<Name inkl. Argumente>|<Befehl>|<Beschreibung>
# direkt ueber der jeweiligen Definition. Ein Literal-Pipe im Feld wird als
# \| geschrieben. `dhelp` und `dvm shell aliases-list` lesen diese Zeilen.

case $- in
    *i*) ;;
    *) return 0 2>/dev/null ;;
esac

# Pfad dieser Datei fuer dhelp merken (bash und zsh).
if [ -n "${BASH_VERSION:-}" ]; then
    _DVM_ALIAS_FILE="${BASH_SOURCE[0]}"
elif [ -n "${ZSH_VERSION:-}" ]; then
    eval '_DVM_ALIAS_FILE="${(%):-%x}"'
else
    _DVM_ALIAS_FILE=""
fi

# mtime der Datei merken, um Aenderungen (z.B. nach 'dvm update self') beim
# naechsten Prompt automatisch neu zu laden.
if [ -n "${_DVM_ALIAS_FILE:-}" ]; then
    _DVM_ALIAS_MTIME="$(command stat -c %Y "$_DVM_ALIAS_FILE" 2>/dev/null)"
fi

# Laedt die Alias-Datei neu, sobald sich ihre mtime geaendert hat.
_dvm_alias_autoreload() {
    # Exit-Code des letzten Befehls erhalten (fuer Prompts, die $? anzeigen)
    _dvm_rc=$?
    if [ -n "${_DVM_ALIAS_FILE:-}" ] && [ -r "$_DVM_ALIAS_FILE" ]; then
        _dvm_m="$(command stat -c %Y "$_DVM_ALIAS_FILE" 2>/dev/null)"
        if [ -n "$_dvm_m" ] && [ "$_dvm_m" != "${_DVM_ALIAS_MTIME:-}" ]; then
            . "$_DVM_ALIAS_FILE"
            printf 'dvm: Aliase aktualisiert (dhelp für Übersicht)\n' >&2
        fi
        unset _dvm_m
    fi
    return "$_dvm_rc"
}

# Hook genau einmal registrieren (re-sourcing darf ihn nicht doppeln).
if [ -n "${BASH_VERSION:-}" ]; then
    case "${PROMPT_COMMAND:-}" in
        *_dvm_alias_autoreload*) ;;
        *) PROMPT_COMMAND="_dvm_alias_autoreload${PROMPT_COMMAND:+;$PROMPT_COMMAND}" ;;
    esac
elif [ -n "${ZSH_VERSION:-}" ]; then
    eval 'autoload -Uz add-zsh-hook 2>/dev/null && add-zsh-hook precmd _dvm_alias_autoreload'
fi

# ---------------------------------------------------------------------------
# Compose
# ---------------------------------------------------------------------------
#@ Compose|dcd|docker compose down|Compose-Stack stoppen
alias dcd='docker compose down'
#@ Compose|dcu|docker compose up|Compose-Stack starten
alias dcu='docker compose up'
#@ Compose|dcud|docker compose up -d|Compose-Stack im Hintergrund starten
alias dcud='docker compose up -d'
#@ Compose|dcr|docker compose restart|Compose-Stack neu starten
alias dcr='docker compose restart'
#@ Compose|dcp|docker compose pull|Compose-Images aktualisieren
alias dcp='docker compose pull'
#@ Compose|dcps|docker compose ps|Compose-Container anzeigen
alias dcps='docker compose ps'
#@ Compose|dcl|docker compose logs -f --tail=100|Compose-Logs live verfolgen
alias dcl='docker compose logs -f --tail=100'
#@ Compose|dcupdate|docker compose pull && docker compose up -d --remove-orphans|Compose-Stack aktualisieren
alias dcupdate='docker compose pull && docker compose up -d --remove-orphans'

# ---------------------------------------------------------------------------
# Docker
# ---------------------------------------------------------------------------
#@ Docker|dps|docker ps|Laufende Container anzeigen
alias dps='docker ps'
#@ Docker|dpsa|docker ps -a|Alle Container anzeigen
alias dpsa='docker ps -a'
#@ Docker|dimg|docker images|Images anzeigen
alias dimg='docker images'
#@ Docker|dst|docker stats --no-stream|Ressourcenverbrauch (einmalig)
alias dst='docker stats --no-stream'
#@ Docker|dprune|docker system prune|Ungenutzte Docker-Daten entfernen
alias dprune='docker system prune'

# Evtl. vorhandene gleichnamige Aliase entfernen, sonst schlaegt die
# Funktionsdefinition fehl (Alias wird bei 'name() {' expandiert).
for _dvm_fn in _dvm_history hs ds dl dex dip dcdir dhelp; do
    unalias "$_dvm_fn" 2>/dev/null
done
unset _dvm_fn

#@ Docker|dl <container>|docker logs -f --tail 200|Logs eines Containers verfolgen
dl() {
    if [ "$#" -lt 1 ]; then
        echo "Verwendung: dl <container>" >&2
        return 1
    fi
    docker logs -f --tail 200 "$@"
}

#@ Docker|dex <container> [cmd]|docker exec -it|Shell/Befehl im Container ausführen
dex() {
    if [ "$#" -lt 1 ]; then
        echo "Verwendung: dex <container> [befehl]" >&2
        return 1
    fi
    _dvm_dex_container="$1"
    shift
    if [ "$#" -gt 0 ]; then
        docker exec -it "$_dvm_dex_container" "$@"
    elif docker exec "$_dvm_dex_container" which bash >/dev/null 2>&1; then
        docker exec -it "$_dvm_dex_container" bash
    else
        docker exec -it "$_dvm_dex_container" sh
    fi
    _dvm_dex_rc=$?
    unset _dvm_dex_container _dvm_dex_rc
    return "$_dvm_dex_rc"
}

#@ Docker|dip <container>|docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}'|IP-Adressen eines Containers
dip() {
    if [ "$#" -lt 1 ]; then
        echo "Verwendung: dip <container>" >&2
        return 1
    fi
    docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$1"
}

#@ Docker|dcdir <container>|cd <compose working_dir>|In das Compose-Verzeichnis wechseln
dcdir() {
    if [ "$#" -lt 1 ]; then
        echo "Verwendung: dcdir <container>" >&2
        return 1
    fi
    _dvm_dir="$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$1" 2>/dev/null)"
    if [ -z "$_dvm_dir" ] || [ "$_dvm_dir" = "<no value>" ]; then
        echo "Container '$1' gehört zu keinem Compose-Projekt (kein Arbeitsverzeichnis gefunden)." >&2
        unset _dvm_dir
        return 1
    fi
    cd "$_dvm_dir" || { unset _dvm_dir; return 1; }
    unset _dvm_dir
}

# ---------------------------------------------------------------------------
# Suche & Sonstiges
# ---------------------------------------------------------------------------

# History durchsuchen (case-insensitive, alle Argumente müssen vorkommen)
_dvm_history() {
    if [ -n "$ZSH_VERSION" ]; then
        # zsh zeigt bei "history" nur die letzten 16 Einträge
        fc -l 1
    else
        history
    fi
}

#@ Suche & Sonstiges|hs [begriff ...]|history \| grep -i|Shell-History durchsuchen (zsh: fc -l 1)
hs() {
    if [ "$#" -eq 0 ]; then
        _dvm_history
        return 0
    fi
    _dvm_hs_data="$(_dvm_history)"
    for _dvm_hs_arg in "$@"; do
        _dvm_hs_data="$(printf '%s\n' "$_dvm_hs_data" | grep -i -- "$_dvm_hs_arg")"
    done
    printf '%s\n' "$_dvm_hs_data"
    unset _dvm_hs_data _dvm_hs_arg
}

#@ Suche & Sonstiges|ds [begriff]|docker ps \| awk (Kopfzeile bleibt)|docker ps nach Begriff filtern
ds() {
    if [ "$#" -eq 0 ]; then
        docker ps
        return 0
    fi
    docker ps | awk -v pat="$*" 'NR==1 || index(tolower($0), tolower(pat))'
}

#@ Suche & Sonstiges|dpsi|dvm ps|Interaktiver Container-Browser
alias dpsi='dvm ps'
#@ Suche & Sonstiges|dvmu|dvm update self|dvm selbst aktualisieren
alias dvmu='dvm update self'
#@ Suche & Sonstiges|cc|clear|Bildschirm leeren
alias cc='clear'

#@ Suche & Sonstiges|dhelp|dhelp|Übersicht aller Aliase anzeigen
dhelp() {
    _dvm_help_file="${_DVM_ALIAS_FILE:-}"
    if [ -z "$_dvm_help_file" ] || [ ! -r "$_dvm_help_file" ]; then
        _dvm_help_repo="$(cat /etc/dvm/repo_path 2>/dev/null)"
        _dvm_help_file="${_dvm_help_repo}/shell/dvm_aliases.sh"
    fi
    if [ ! -r "$_dvm_help_file" ]; then
        printf 'dhelp: Alias-Datei nicht gefunden\n' >&2
        unset _dvm_help_file _dvm_help_repo
        return 1
    fi
    printf '\n  dvm Shell-Aliase\n  =================\n\n'
    awk '
        /^#@ / {
            line = substr($0, 4)
            gsub(/\\[|]/, "\001", line)
            if (split(line, f, "[|]") < 4) next
            group = f[1]
            name = f[2]
            desc = f[4]
            gsub(/\001/, "|", group)
            gsub(/\001/, "|", name)
            gsub(/\001/, "|", desc)
            if (group != last) {
                if (have) printf "\n"
                printf "  %s\n", group
                last = group
                have = 1
            }
            printf "    %-22s %s\n", name, desc
        }
        END { printf "\n" }
    ' "$_dvm_help_file"
    unset _dvm_help_file _dvm_help_repo
}

alias dvm-aliases='dhelp'

# Eigene Aliase (wird von dvm nicht überschrieben)
[ -f "$HOME/.dvm_aliases.local" ] && . "$HOME/.dvm_aliases.local"
