#!/usr/bin/env bash
# Arch + Hyprland rendszer visszaállítása a repóból.
# Előfeltétel: friss Arch telepítés (archinstall, minimal), a felhasználód: Roland,
# hálózat működik. Futtatás a repó gyökeréből:  ./install.sh [--etc] [--no-packages]
#
#   --etc          a /etc alatti fájlokat is visszamásolja (előbb .pre-restore mentés készül)
#   --no-packages  kihagyja a csomagtelepítést
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DO_ETC=0; DO_PKG=1
for a in "$@"; do
  case "$a" in
    --etc) DO_ETC=1 ;;
    --no-packages) DO_PKG=0 ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) echo "ismeretlen kapcsoló: $a" >&2; exit 1 ;;
  esac
done

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

[ "$(id -u)" -ne 0 ] || { echo "Ne rootként futtasd, a script kér sudo-t, ha kell." >&2; exit 1; }
[ "$USER" = "Roland" ] || echo "FIGYELEM: a konfigok /home/Roland útvonalakat tartalmaznak, a jelenlegi user: $USER" >&2

# 1) Csomagok ---------------------------------------------------------------
if [ "$DO_PKG" -eq 1 ]; then
  say "Alapcsomagok"
  sudo pacman -S --needed --noconfirm git base-devel rsync

  say "Hivatalos csomagok"
  # --needed: ami már fent van, azt kihagyja. A hiányzó/átnevezett csomagot jelzi, de nem állítja meg a többit.
  grep -vE '^\s*(#|$)' "$REPO/packages/pkglist.txt" | sudo pacman -S --needed --noconfirm - \
    || echo "Néhány csomag nem települt, nézd át a fenti hibát." >&2

  say "yay (AUR-helper)"
  if ! command -v yay >/dev/null; then
    tmp="$(mktemp -d)"
    git clone https://aur.archlinux.org/yay.git "$tmp/yay"
    (cd "$tmp/yay" && makepkg -si --noconfirm)
    rm -rf "$tmp"
  fi

  say "AUR csomagok"
  grep -vE '^\s*(#|$)' "$REPO/packages/aur-pkglist.txt" | grep -vx yay | xargs -r yay -S --needed --noconfirm \
    || echo "Néhány AUR-csomag nem települt." >&2
fi

# 2) Konfigok, scriptek, háttér ------------------------------------------------
say "Konfigok a ~/.config alá"
mkdir -p ~/.config ~/.local/bin ~/Pictures/wallpapers
rsync -a "$REPO/config/" ~/.config/
rsync -a "$REPO/state/" ~/.config/

say "Scriptek a ~/.local/bin alá"
rsync -a "$REPO/bin/" ~/.local/bin/
chmod +x ~/.local/bin/* 2>/dev/null || true

say "Háttérképek / videók"
rsync -a "$REPO/wallpapers/" ~/Pictures/wallpapers/

say "Indítók (GTA stb.) és ikonok"
mkdir -p ~/.local/share/applications ~/.local/share/icons
rsync -a "$REPO/launchers/applications/" ~/.local/share/applications/
rsync -a "$REPO/launchers/icons/" ~/.local/share/icons/
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q ~/.local/share/icons/hicolor 2>/dev/null || true
echo "A játékfájlok NEM részei a repónak: másold vissza ~/Main/Jatekok alá (GTA1, Vice City...) és a wineprefixes mappát."

say "Shell-fájlok"
for f in .bashrc .bash_profile; do
  [ -f "$REPO/$f" ] || continue
  [ -e ~/"$f" ] && [ ! -e ~/"$f".pre-restore ] && cp ~/"$f" ~/"$f".pre-restore
  cp "$REPO/$f" ~/"$f"
done

# 3) /etc (opcionális) ------------------------------------------------------
if [ "$DO_ETC" -eq 1 ]; then
  say "/etc fájlok (mentés: *.pre-restore)"
  put() { # put <repo-fájl> <cél>
    local src="$REPO/etc/$1" dst="$2"
    [ -e "$dst" ] && [ ! -e "$dst.pre-restore" ] && sudo cp -a "$dst" "$dst.pre-restore"
    sudo install -Dm644 "$src" "$dst"
  }
  put pacman.conf        /etc/pacman.conf
  put locale.gen         /etc/locale.gen
  put locale.conf        /etc/locale.conf
  put vconsole.conf      /etc/vconsole.conf
  put tlp.conf           /etc/tlp.conf
  put sddm.conf.d/theme.conf /etc/sddm.conf.d/theme.conf
  put systemd/system/cpu-throttle.service    /etc/systemd/system/cpu-throttle.service
  put systemd/system/thermal-guard.service   /etc/systemd/system/thermal-guard.service
  sudo locale-gen
  sudo systemctl daemon-reload
  echo "Kihagyva (hardverfüggő, kézzel nézd át): etc/mkinitcpio.conf, etc/grub"
fi

# 4) Szolgáltatások ----------------------------------------------------------
say "Rendszer-szolgáltatások bekapcsolása"
while read -r u; do
  [ -z "$u" ] && continue
  # csak ha a unit létezik (hiányzó csomag miatt ne álljon meg)
  if systemctl cat "$u" >/dev/null 2>&1; then sudo systemctl enable "$u" || true
  else echo "kihagyva (nincs ilyen unit): $u"; fi
done < "$REPO/packages/system-units.txt"

say "Felhasználói szolgáltatások bekapcsolása"
systemctl --user daemon-reload || true
while read -r u; do
  [ -z "$u" ] && continue
  if systemctl --user cat "$u" >/dev/null 2>&1; then systemctl --user enable "$u" || true
  else echo "kihagyva (nincs ilyen unit): $u"; fi
done < "$REPO/packages/user-units.txt"

say "Kész. Indítsd újra a gépet; az SDDM-ből Hyprland-munkamenetet válassz."
echo "Nem része a repónak: SSH/GPG-kulcsok, böngészőprofilok, saját fájlok, fstab. Ezeket külön kell visszaállítani."
