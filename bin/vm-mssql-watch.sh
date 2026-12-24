#!/bin/bash
# Elindítja az SQL Servert (mssql.service), amikor a VM elindul,
# és leállítja, amikor a VM leáll. Mindkettőről asztali értesítést küld.
VM="${VM_NAME:-Windows 11 Licenced}"
URI="qemu:///system"
APP="SQL Server"
ICON="network-server"

notify() { notify-send -a "$APP" -i "$ICON" "$@" 2>/dev/null || true; }

start_sql() {
  systemctl --user is-active --quiet mssql.service && return
  notify -t 5000 "SQL Server indul…" "A(z) „$VM” VM elindult."
  if systemctl --user start mssql.service; then
    notify -t 5000 "SQL Server elindult" "Elérhető: localhost:1433"
  else
    notify -u critical "SQL Server indítása sikertelen" "Részletek: journalctl --user -u mssql"
  fi
}

stop_sql() {
  systemctl --user is-active --quiet mssql.service || return
  if systemctl --user stop mssql.service; then
    notify -t 5000 "SQL Server leállt" "A(z) „$VM” VM leállt."
  else
    notify -u critical "SQL Server leállítása sikertelen" "Részletek: journalctl --user -u mssql"
  fi
}

# Induláskor igazodjon a VM aktuális állapotához
if [ "$(virsh -c "$URI" domstate "$VM" 2>/dev/null)" = "running" ]; then
  start_sql
else
  stop_sql
fi

# Ha a libvirtd újraindul, a virsh kilép; a systemd újraindítja ezt a szkriptet
virsh -c "$URI" event --domain "$VM" --event lifecycle --loop | while read -r line; do
  echo "$line"
  case "$line" in
    *": Started "*) start_sql ;;
    *": Stopped "*) stop_sql ;;
  esac
done
