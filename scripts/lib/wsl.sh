# Windows, seen from WSL: where scripts/install-windows puts the Windows build, and what it asks
# Windows. Sourced, never run.
#
#   . "$(dirname "${BASH_SOURCE[0]}")/lib/wsl.sh"
#   is_wsl && dir=$(windows_folder LOCALAPPDATA)
#
# Copied from Clipper's scripts/lib/wsl.sh, with one addition: the folder Windows' programs are
# run from is WSL_WINDOWS_CWD (/mnt/c unless set), so scripts/tests/test_install_windows.py can
# run these against stand-ins on a machine that is not WSL.

# Where a Windows program runs from: cmd.exe and powershell.exe refuse a WSL working directory (a
# UNC path) with a warning.
WSL_WINDOWS_CWD="${WSL_WINDOWS_CWD:-/mnt/c}"

# Whether this shell runs under WSL. WSL sets WSL_DISTRO_NAME in every process it starts.
is_wsl() {
    [ -n "${WSL_DISTRO_NAME:-}" ]
}

# Prints the WSL path of the folder a Windows environment variable names: USERPROFILE is
# /mnt/c/Users/<you>, LOCALAPPDATA is /mnt/c/Users/<you>/AppData/Local. Asks Windows itself,
# through cmd.exe and WSL interop: a console program whose output comes back here, no window.
windows_folder() {
    local name="$1" value
    if ! command -v cmd.exe >/dev/null 2>&1; then
        echo "cmd.exe is not on PATH: is WSL interop off? (needed to find %$name%)" >&2
        return 1
    fi
    if ! value=$(cd "$WSL_WINDOWS_CWD" && cmd.exe /d /c "echo %$name%" | tr -d '\r') \
        || [ -z "$value" ] || [ "$value" = "%$name%" ]; then
        echo "Windows did not say where %$name% is (cmd.exe /d /c \"echo %$name%\")" >&2
        return 1
    fi
    wslpath -u "$value"
}

# Prints the user's own PATH as Windows keeps it (HKCU\Environment), its entries separated by
# semicolons, through powershell.exe; nothing when it has none.
windows_user_path() {
    if ! command -v powershell.exe >/dev/null 2>&1; then
        echo "powershell.exe is not on PATH: is WSL interop off? (needed to read your PATH)" >&2
        return 1
    fi
    (cd "$WSL_WINDOWS_CWD" && powershell.exe -NoProfile -NonInteractive -Command \
        "[Environment]::GetEnvironmentVariable('Path', 'User')" | tr -d '\r')
}
