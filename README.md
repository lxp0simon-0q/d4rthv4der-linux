# d4rthv4der Linux

A tiny, fast Arch Linux ISO for an old laptop (Intel i5-4210U, 4 GB RAM).
Everything is compiled by **GitHub Actions**, so the laptop never builds anything:
you download the finished `.iso` artifact, write it to a USB stick and boot it.

- **ISO label:** `D4RTHV4DER`
- **Hostname:** `d4rthv4der`
- **Desktop:** niri (scrollable tiling Wayland compositor, Rust)
- **Theme:** dark red / black in waybar, alacritty and fuzzel
- **Boot menu:** 2 entries — `Live Environment` (runs in RAM) and `Installer Mode`
- **zram** with `zstd` on the live ISO *and* on the installed system

## What is inside

| Job | Tool |
| --- | --- |
| Shell | `fish` (aliases: `ls` → `eza`, `cat` → `bat`, `top` → `btop`, `fm` → `yazi`) |
| Terminal | `alacritty` |
| Launcher | `fuzzel` (`Mod+D`) |
| Bar | `waybar` (workspaces, window title, wifi, battery, volume, clock, tray) |
| File manager | `yazi` (`Mod+Shift+Y`) |
| Monitor | `btop` (`Mod+Shift+T`) |
| CLI | `eza`, `bat`, `ripgrep`, `zoxide` (`z <dir>`) |
| AUR helper | `paru` (built from the AUR during the CI run) |
| Browser | `firefox` |
| Network / audio | `NetworkManager` / `pipewire` + `wireplumber` |
| Memory | `zram-generator`, zstd, `min(ram / 2, 4096)` MiB |

No login manager: `getty` auto-logs in on tty1 and `niri-session` starts immediately.

## Repository layout

```
.github/workflows/build.yml          GitHub Actions: builds the ISO, uploads the artifact
.github/scripts/build-paru.sh        builds paru-bin from the AUR into the ISO
archiso/
├── profiledef.sh                    branding, boot modes, perms
├── packages.x86_64                  packages for the LIVE iso
├── pacman.conf                      pacman used while building
├── grub/grub.cfg                    UEFI boot menu (Live + Installer)
├── syslinux/syslinux.cfg            legacy BIOS boot menu (Live + Installer)
└── airootfs/                        files copied into the ISO root filesystem
    ├── etc/hostname | locale.conf | vconsole.conf
    ├── etc/fish/conf.d/00-d4rthv4der.fish      aliases + niri/installer autostart
    ├── etc/systemd/zram-generator.conf         zram + zstd
    ├── etc/systemd/system/getty@tty1.service.d/autologin.conf
    ├── etc/skel/.config/{niri,waybar,alacritty,fuzzel}/   dark red/black configs
    ├── usr/local/bin/d4rthv4der-install        guided installer
    └── usr/share/d4rthv4der/packages.installer packages for the INSTALLED system
```

## 1. Put the files on GitHub

1. Create an empty repository on GitHub, e.g. `d4rthv4der-linux` (no README, no .gitignore).
2. Upload this whole folder. Easiest: on the repository page click
   **Add file → Upload files**, drag the files/folders in and press **Commit changes**.
   (Command line alternative, in this folder:)
   ```bash
   git init
   git add .
   git commit -m "d4rthv4der Linux"
   git branch -M main
   git remote add origin https://github.com/<your-user>/d4rthv4der-linux.git
   git push -u origin main
   ```
3. Do not rename `.github/` — GitHub only finds the workflow there.

## 2. Start the build

The push to `main` starts the build automatically. To start it by hand:
**Actions → Build d4rthv4der Linux ISO → Run workflow → Run workflow**.

The job runs an `archlinux` container on a free `ubuntu-latest` runner:

1. installs `archiso`, `grub`, `syslinux`, ...
2. builds `paru-bin` from the AUR into the ISO
3. runs `mkarchiso -v -w /tmp/archiso-work -o out archiso`
4. uploads `out/*.iso` (+ `.sha256`) as the artifact **d4rthv4der-linux-iso**

When the run is green (≈20–45 min, mostly downloads), open the run, scroll to
**Artifacts** and download `d4rthv4der-linux-iso.zip`, then unzip the `.iso`.

> Artifacts expire after 30 days (`retention-days: 30` in the workflow).

### The ISO is booted before the build is called green

`mkarchiso` exiting 0 means the files were assembled, not that the result
works. So the `boot-test` job (a matrix of `bios` and `uefi`) downloads the
fresh ISO, boots it in QEMU on SeaBIOS and on OVMF, and waits up to 15 minutes
for the live session to reach niri.

It does not need anything special inside the ISO: niri spawns
`swaybg -c 1a0000`, so a working desktop paints the whole screen that dark red.
The job checks the emulated screen with the QEMU monitor's `screendump` and
passes as soon as at least 50% of the pixels are the wallpaper colour. A panic,
a niri crash or a session that never autostarts leaves a black screen, so the
run fails. Screenshots and the QEMU/serial logs are uploaded as
`boot-<firmware>-diagnostics` (kept 7 days), also when the run fails.

To run it locally on the built ISO (needs `qemu-system-x86`, `edk2-ovmf`,
`python`):
```bash
python .github/scripts/qemu-smoke-test.py --iso out/d4rthv4der-linux-*.iso --firmware uefi
```

## 3. Write the USB stick

Linux/macOS:
```bash
sudo dd if=d4rthv4der-linux-*.iso of=/dev/sdX bs=4M status=progress oflag=sync
```
(`/dev/sdX` is the **stick**, not a partition — check with `lsblk`.)

On Windows use **Rufus** (GPT/UEFI or MBR/BIOS both work) or **balenaEtcher**.

## 4. Boot menu

Both boot loaders show the same two entries:

1. **Live Environment** — boots straight into niri, runs in RAM, does not touch the disk.
2. **Installer Mode** — starts `d4rthv4der-install` on tty1:
   choose a disk (it must be typed as `ERASE`), 512 MiB EFI + ext4 root are created,
   packages are downloaded, and the *identical* configs (`niri`, `waybar`,
   `alacritty`, `fuzzel`, `fish`, `zram`) are copied to the new system.
   The installer asks for username (default `d4rth`), passwords, timezone and keyboard.

Afterwards remove the stick and reboot: the installed system auto-logs in as your
user and starts the same niri desktop.

## Handy keys

| Keys | Action |
| --- | --- |
| `Mod+Return` / `Mod+T` | alacritty |
| `Mod+D` | fuzzel launcher |
| `Mod+Shift+T` | btop |
| `Mod+Shift+Y` | yazi |
| `Mod+Shift+B` | firefox |
| `Mod+Q` | close window |
| `Mod+1..9` | workspace |
| `Mod+Shift+E` | quit niri |
| `Mod+Shift+/` | all niri hotkeys |

## Notes

- `packages.x86_64` is for the live ISO, `packages.installer` for the installed
  system; keep the common tools in sync when you add one.
- `paru` is injected by CI (`airootfs/usr/bin/paru` + `airootfs/etc/paru.conf`
  are git-ignored). A local `mkarchiso` build works too, only without paru.
- The live session runs as `root` (normal for a live ISO); the installed system
  uses a normal user with `sudo`.
- To change the theme, edit `etc/skel/.config/{waybar/style.css,alacritty/alacritty.toml,fuzzel/fuzzel.ini,niri/config.kdl}`
  and rebuild.
