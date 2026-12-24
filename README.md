# Arch + Hyprland rendszerkonfig

Ebből a repóból újra felépíthető a gép beállítása egy friss Arch telepítés után.

## Tartalom

| Mappa / fájl | Mi ez | Hova kerül |
|---|---|---|
| `config/` | Hyprland (`hyprland.lua`), rofi, waybar, mpvpaper, mpv, kitty, conky, fnott, gtk, systemd user unitok | `~/.config/` |
| `bin/` | saját scriptek (háttérvezérlés, ocean-beat, vice-viz, hotspot stb.) | `~/.local/bin/` |
| `wallpapers/` | a laptop videós/villogó háttere és a monitor háttere (~36 MB) | `~/Pictures/wallpapers/` |
| `state/ocean-beach/` | a háttér-hatások kapcsolói (`wall_mode`, `lights_off`, `parallax` ...) | `~/.config/ocean-beach/` |
| `etc/` | pacman.conf, tlp, sddm, saját systemd unitok, locale; `mkinitcpio.conf` és `grub` csak referencia | `/etc/` (`--etc`) |
| `packages/` | hivatalos (`pkglist.txt`) és AUR (`aur-pkglist.txt`) csomagok, bekapcsolt szolgáltatások | |
| `.bashrc`, `.bash_profile` | shell | `~/` |

## Telepítés

1. Telepíts alap Archot (`archinstall`, minimal profil, felhasználó: `Roland`, NetworkManager).
2. Belépés után:
   ```bash
   sudo pacman -S --needed git
   git clone <ennek-a-repónak-az-URL-je> ~/dotfiles
   cd ~/dotfiles
   ./install.sh --etc
   ```
   Kapcsolók: `--etc` (a /etc fájlok visszamásolása, előtte `.pre-restore` mentés), `--no-packages` (csomagtelepítés kihagyása).
3. Újraindítás, majd SDDM-ben Hyprland.

## Ami nincs a repóban

- SSH/GPG-kulcsok, tokenek, jelszavak, böngészőprofilok (Chrome, Firefox, Vesktop, Spotify), `~/.claude`
- `/etc/fstab` (UUID-k gépenként mások)
- személyes fájlok (dokumentumok, képek, játékok)
- a `neon-dispatch` projekt kódja: a hozzá tartozó systemd unitok megvannak, de a projekt maga nincs

## Tudnivalók

- A konfigok `/home/Roland/...` abszolút útvonalakat használnak, ezért a felhasználónév `Roland` legyen.
- A `mkinitcpio.conf` és a `grub` fájl csak referencia: hardverfüggő, a script nem írja felül.
- A régi `*.bak*` mentések és a naplók (`*.log`) szándékosan kimaradtak. A verziókövetést a git adja.
- Csomaglista frissítése:
  ```bash
  pacman -Qqen > packages/pkglist.txt
  pacman -Qqem > packages/aur-pkglist.txt
  ```
