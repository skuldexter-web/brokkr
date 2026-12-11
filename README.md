<p align="center">
  <img src="assets/brokkr-icon.png" width="128" alt="Brokkr">
</p>

<h1 align="center">ᛒᚱᛟᚲᚲᚱ &nbsp;BROKKR</h1>

<p align="center">
  <b>A desktop companion for Kali Linux with the BlackArch arsenal built in.</b><br>
  A pixel-art dwarven smith lives on your desktop. Talk to him, browse 1,845 tools,
  and install exactly the one you need, only after you say yes.
</p>

<p align="center">
  <img alt="Kali Linux only" src="https://img.shields.io/badge/platform-Kali%20Linux%20only-00f0ff?style=flat-square">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-ff2bd6?style=flat-square">
  <img alt="GTK 3" src="https://img.shields.io/badge/GUI-GTK%203-39ff9f?style=flat-square">
  <img alt="No pip dependencies" src="https://img.shields.io/badge/pip%20deps-none-ffc83d?style=flat-square">
  <img alt="MIT" src="https://img.shields.io/badge/license-MIT-lightgrey?style=flat-square">
</p>

<p align="center"><img src="assets/brokkr-moods.png" alt="Brokkr's moods: idle, walking, talking, thinking, forging, alert, happy, asleep"></p>

> [!WARNING]
> **Authorised use only.** Brokkr indexes, installs and launches offensive security tools.
> Use them only on systems, networks, applications, radio spectrum and devices that you own, or that you have
> **explicit written permission** to test. Unauthorised access, interception, deauthentication or jamming is a
> crime in most countries (e.g. NL Sr. art. 138ab, the UK Computer Misuse Act, the US CFAA). Transmitting on
> radio frequencies may need a licence. Brokkr asks you to accept this once, on first launch.

---

## Contents

- [Why Brokkr](#why-brokkr)
- [Screenshots](#screenshots)
- [Features](#features)
- [Install](#install)
- [Using the companion](#using-the-companion)
- [Talking to Brokkr (local AI)](#talking-to-brokkr-local-ai)
- [How installing works](#how-installing-works)
- [Hardware sentinel](#hardware-sentinel)
- [Command line](#command-line)
- [Configuration and files](#configuration-and-files)
- [Updating and uninstalling](#updating-and-uninstalling)
- [Project layout](#project-layout)
- [Development](#development)
- [Credits](#credits)

## Why Brokkr

[BlackArch](https://blackarch.org) maintains one of the largest catalogs of pentesting tools, but its repository is
**Arch-based**, so you can't point Kali's apt or pacman at it. Brokkr uses the BlackArch list **only as an index**.
For each tool it picks the best way to install it *on Kali*:

**Kali apt package → pip (private venv) → Go → git clone from upstream**

It never mass-installs anything. You pick one tool, you see the exact commands, you confirm, and then it installs.

Brokkr is named after the dwarven smith in Norse myth who forged Mjölnir. Here he forges your toolkit, one tool
at a time.

## Screenshots

| | |
|---|---|
| ![Companion](assets/screenshots/companion.png) <br> **The companion** spots hardware you plug in (here an RTL-SDR) and suggests tools. | ![Chat](assets/screenshots/chat.png) <br> **Forge chat**: ask in plain language. Every tool he names becomes a chip you can launch, install or explain. <sub>(The model reply shown is a scripted demo. Real answers come from your local Ollama model.)</sub> |
| ![Confirm](assets/screenshots/confirm.png) <br> **Install on demand**: the exact commands, shown before anything runs. | ![Menu](assets/screenshots/menu.png) <br> **Right-click menu**: favourites, recent tools, updates, proactive mode, settings. |

![Arsenal](assets/screenshots/arsenal.png)
**The Arsenal**: 45 categories, keyword search with synonyms ("wifi handshake", "sdr", "adsb"), installed/not-installed
status, the install plan for each tool, usage/man pages, and one-click launch.

<details>
<summary>First-launch disclaimer</summary>

![Consent](assets/screenshots/consent.png)
</details>

## Features

**The arsenal**
- **1,845 tools** in 45 categories: the full BlackArch catalog (1,758) plus 87 Kali essentials (nmap, burpsuite,
  aircrack-ng, kismet, rtl-sdr, gqrx and more), merged into one index.
- **Search** by keyword and category, with synonyms (`wifi` ↔ `wireless`/`802.11`, `sdr` ↔ `radio`/`rtl`,
  `wardriving` ↔ `gps`/`kismet` …) and typo suggestions ("did you mean `aircrack-ng`?").
- **Per-tool info**: description, category, upstream URL, the resolved install method, and usage (man page, then
  `--help`, then the cloned README).
- **Installed vs not installed**, detected from Brokkr's own records, `dpkg` and your `PATH`, so tools you already
  have are recognised.
- **Launch**: GUI tools start directly. CLI tools open in your terminal (qterminal, xfce4-terminal, gnome-terminal,
  konsole, xterm …) with the command in your shell history, and the shell stays open afterwards.
- **Favourites and recent tools**, in the arsenal and in the pet's right-click menu.
- **Update** the catalog from BlackArch online, and update installed tools (apt `--only-upgrade`,
  `git pull --ff-only` plus rebuild, `pip --upgrade`).

**The companion**
- A **pixel-art dwarven smith** in a transparent, click-through window. He idles, walks along the bottom of your
  screen, can be dragged around, falls asleep when you're away, and hammers on his anvil while a tool installs.
- **Speech bubbles** for tips, hardware events and install progress.
- **Forge chat**: talk to him like a chatbot, backed by **your local Ollama**. No cloud and no API keys.
- **Proactive modes**: `off` · `quiet` (hardware events only) · `chatty` (plus occasional tips).
- **Hardware sentinel**: notices SDR dongles, Wi-Fi adapters (including monitor mode), Bluetooth, GPS pucks,
  sub-GHz/nRF24/ZigBee sticks, Proxmark, iPhones/iPads and more, and suggests matching tools.

**Engineering**
- Kali Linux / Debian only, on purpose. No Windows or cross-platform code paths.
- **Pure Python standard library** plus Kali's preinstalled GTK 3 bindings (`python3-gi`). Nothing to `pip install`.
- **Graceful degradation**: without a display you get a full CLI; without Ollama the chat answers from the catalog;
  without network the bundled catalog still works.

## Install

Requirements: Kali Linux (rolling) or another Debian-family distro, Python 3.10+, and an X11 desktop for the pet
(Kali's default XFCE is ideal). On Wayland the pet runs through XWayland.

```bash
git clone https://github.com/skuldexter-web/brokkr.git
cd brokkr
./install.sh
```

The installer:

1. checks that you're on Kali/Debian (and refuses anything else),
2. lists any missing apt packages (`python3-gi gir1.2-gtk-3.0 python3-gi-cairo git python3-venv`, normally all
   present on Kali) and **asks** before running `sudo apt install`,
3. copies the app to `~/.local/share/brokkr/app`, writes the `brokkr` command to `~/.local/bin`, and adds a menu
   entry with an icon,
4. offers (default **no**) to start Brokkr when you log in,
5. runs `brokkr doctor`.

No root is needed apart from that optional apt step. Use `./install.sh --dev` to run from your checkout (symlink)
while you hack on it.

**Without installing:** `python3 -m brokkr` from the repo folder works as well.

## Using the companion

Start it from the app menu (**Brokkr**) or with:

```bash
brokkr            # same as: brokkr gui
```

| Action on the smith | What happens |
|---|---|
| **Click** | open/close the forge chat |
| **Double-click** | open the Arsenal |
| **Right-click** | menu: chat, arsenal, favourites, recent, update catalog/tools, proactive mode, walk around, settings, quit |
| **Drag** | move him. He remembers the spot. With *walk around* on, he drops to the bottom of the screen. |

In the **Arsenal**, double-click or press Enter on a tool to launch it (or install it if it's missing). Ctrl+F jumps
to search. You can pass arguments and tick *sudo* before launching.

**Chat commands**

```
/search <words>    search the catalog          /install <tool>   install (asks first)
/info <tool>       details + install plan      /run <tool>       launch
/fav <tool>        toggle favourite            /favs, /recent    lists
/hw                detected hardware           /model [name]     show/switch Ollama model
/update-catalog    refresh from BlackArch      /clear, /help
```

## Talking to Brokkr (local AI)

Brokkr's brain is a **local [Ollama](https://ollama.com)** server. Nothing leaves your machine.

```bash
# install Ollama (see https://ollama.com/download for Linux), then:
ollama serve &                 # if it isn't already running as a service
ollama pull qwen2.5:7b         # or llama3.1:8b, mistral, gemma2 ... anything works
brokkr ask "how do I decode 433 MHz weather sensors with my rtl-sdr?"
```

- For each question Brokkr sends the model a small **catalog context**: the most relevant tools from his index,
  your detected hardware and your favourites. The model therefore recommends tools that exist in the arsenal,
  and every tool he names becomes a clickable chip.
- He auto-picks an installed model (preferring `qwen2.5`, `llama3.1` …). Pin one in Settings or with `/model`.
- **He cannot install anything by himself.** He can only recommend. Installs always go through the confirmation
  dialog.
- His persona refuses to help against targets you aren't authorised to test.
- **No Ollama?** The chat switches to *catalog mode* and answers with the best catalog matches. Everything else
  keeps working.

## How installing works

```
 you pick a tool ──► resolver builds a plan ──► you see the exact commands ──► you confirm ──► it runs
                                                       (or: "Open in terminal")
```

The resolver tries these in order:

| # | Method | When | What runs |
|---|---|---|---|
| 1 | **apt** | the tool is a known Kali package, or a package with the same name exists in your apt index | `sudo apt-get install -y <pkg>` |
| 2 | **pip** | the tool is a Python package | a private venv under `~/.local/share/brokkr/tools/<tool>` + launcher |
| 3 | **go** | the tool is a Go module | `go install` into Brokkr's tool folder + launcher |
| 4 | **git** | otherwise: the upstream https repo from the catalog (or the BlackArch PKGBUILD's `source`) | `git clone --depth 1` into `~/.local/share/brokkr/tools/<tool>` |

After a git clone, Brokkr detects the build system (Python requirements/pyproject, Go, Cargo, Make, CMake,
Bundler, npm) and **asks a second time** before building, showing those commands too. If you decline, the clone is
kept and marked *partial*.

What Brokkr will **not** do:

- install more than one tool at a time, or anything you didn't ask for,
- run a repo's own `install.sh` / `setup.sh` (it tells you they exist so you can read them first),
- write outside your home directory, except through apt (shown, confirmed, via `sudo`/`pkexec`),
- delete anything outside its own tool folder, or overwrite a file in `~/.local/bin` that it didn't create (it
  uses a `-brokkr` suffix instead),
- clone from anything other than an `https://` URL on GitHub, GitLab, Codeberg or Bitbucket.

Root is obtained with `sudo` (CLI) or `pkexec` (GUI), only for apt steps. Every install, update and removal is
appended to an audit log, `~/.cache/brokkr/logs/install-<tool>.log`: the plan, every command's output and the
result.

> [!NOTE]
> Tools cloned from upstream are third-party code that neither SK7LD nor Kali has audited. Read them before you run
> them, especially before you run them as root.

## Hardware sentinel

Brokkr watches `/sys` (read-only, no root, no extra libraries) and greets new hardware:

| Hardware | Suggested tools (examples) |
|---|---|
| RTL2832U SDR dongle | `rtl-sdr`, `rtl_433`, `gqrx`, `dump1090`, `multimon-ng`, `kalibrate-rtl`, `gr-gsm`, `rtlamr` |
| HackRF One · Airspy · ADALM-Pluto · SDRplay RSP1A | `hackrf`, `gqrx`, `urh`, `inspectrum`, `gnuradio`, `sdrangel`, `sdrpp` |
| YARD Stick One (sub-GHz) | `rfcat`, `rfcrack`, `urh` |
| Ubertooth One · any Bluetooth adapter | `ubertooth`, `btscanner`, `spooftooph`, `bluelog`, `bettercap` |
| Crazyradio PA (nRF24) · RZUSBstick (ZigBee) | `mousejack` · `killerbee` |
| Alfa / Atheros / Realtek / MediaTek / Ralink Wi-Fi, any new Wi-Fi interface | `aircrack-ng`, `kismet`, `hcxdumptool`, `wifite`, `airgeddon`, `bettercap` |
| An interface switching to **monitor mode** | `aircrack-ng`, `kismet`, `hcxdumptool`, `wifite` |
| u-blox 7/8 GPS puck, PL2303 serial (wardriving) | `gpsd`, `kismet`, `giskismet` |
| Proxmark3 | `proxmark3` |
| iPhone / iPad (USB) | `libimobiledevice`, `ifuse` |

Add your own gadgets in `~/.config/brokkr/devices.json` using the same format as
[`brokkr/data/devices.json`](brokkr/data/devices.json):

```json
{ "usb": [ { "id": "1d6b:0104", "name": "My Pi Zero gadget", "kind": "serial", "tools": ["minicom", "screen"] } ] }
```

## Command line

Everything the GUI does is also available in a terminal:

```text
brokkr                       start the desktop companion (default)
brokkr search wifi handshake [-c "WiFi Tools"] [-i] [-n 20]
brokkr categories
brokkr info kismet [--online]        details + install plan (--online: look up the PKGBUILD source if unknown)
brokkr install rtl_433 [--reinstall] always asks first; refuses to run without a terminal
brokkr run aircrack-ng [--sudo] [-w] -- --help
brokkr update [TOOL | --all]
brokkr remove TOOL                   only tools Brokkr installed
brokkr fav [list | add TOOL | rm TOOL]
brokkr recent | status
brokkr update-catalog                refresh from the official BlackArch list
brokkr ask "which tool for ADS-B?"   local Ollama (catalog mode if it's down)
brokkr doctor                        check python/GTK/terminal/apt/git/go/ollama/PATH
```

Exit codes: `0` ok, `1` error/declined, `2` unsupported OS, `3` disclaimer not yet accepted (`doctor` works
without it).

## Configuration and files

Settings are in the GUI (right-click → Settings) or in `~/.config/brokkr/config.json`:

| Key | Default | Meaning |
|---|---|---|
| `ollama_url` | `http://127.0.0.1:11434` | your Ollama server |
| `ollama_model` | *(auto)* | pin a model, e.g. `qwen2.5:7b` |
| `ai_enabled` | `true` | turn the AI off (catalog mode only) |
| `proactive` | `quiet` | `off` · `quiet` · `chatty` |
| `tip_interval_min` | `45` | minutes between tips in chatty mode |
| `roam` | `true` | walk around the bottom of the screen |
| `pet_scale` | `4` | sprite pixel size (2 to 8) |
| `sleep_after_min` | `12` | idle minutes before he naps |
| `bubble_seconds` | `9` | how long bubbles stay up |
| `terminal` | *(auto)* | force a terminal, e.g. `qterminal` |
| `catalog_max_age_days` | `30` | when to suggest a catalog refresh |

| Path | Contents |
|---|---|
| `~/.config/brokkr/` | `config.json`, optional `devices.json` |
| `~/.local/share/brokkr/` | `state.json` (favourites, recent tools, installs), `catalog_online.json`, `tools/` (clones, venvs) |
| `~/.local/bin/` | launchers for pip/go/git tools (marked `brokkr-managed`) |
| `~/.cache/brokkr/` | apt name cache, install audit logs, GUI tool output |

## Updating and uninstalling

- **Catalog:** right-click → *Update catalog*, or `brokkr update-catalog`. This downloads BlackArch's tool list
  and overlays it on the bundled one. The bundled copy remains the fallback.
- **Installed tools:** right-click → *Update installed tools…*, or `brokkr update --all`. You get a list and confirm
  first.
- **Brokkr itself:** `git pull && ./install.sh`
- **Uninstall:** `./uninstall.sh` removes the app, launcher, menu entry and autostart, then asks separately about
  cloned tools and settings. Packages installed with apt are left alone.

## Project layout

```
brokkr/
├── catalog.py      BlackArch + Kali index, synonyms, scoring, suggestions
├── resolver.py     apt → pip → go → git plans (never executes anything)
├── builder.py      post-clone build detection + launchers
├── installer.py    runs a confirmed plan, one at a time, with cancel + logs
├── detector.py     installed? (Brokkr records, dpkg, PATH)
├── launcher.py     GUI direct / CLI in your terminal
├── updater.py      online catalog refresh, tool updates
├── sentinel.py     /sys hardware watcher
├── ai/             Ollama client (stdlib urllib) + Brokkr's brain (RAG over the catalog)
├── gui/            GTK 3: pet, sprite, bubbles, chat, arsenal, dialogs, theme
├── cli.py          the command line
└── data/           blackarch_catalog.json, kali_core.json, overrides.json, devices.json, categories.json
install.sh · uninstall.sh · packaging/brokkr.desktop.in · tests/
```

## Development

```bash
./install.sh --dev                             # run from the checkout
python3 -m unittest discover -s tests -t .     # stdlib only, no network, no root
```

The tests use a temporary `BROKKR_HOME`, a fake apt index, local `file://` git repositories and a fake Ollama
server, so they never touch your system or the internet.

To refine how a tool installs (apt name, GUI flag, binaries), edit `brokkr/data/overrides.json`. PRs welcome.

## Credits

- Tool catalog: [BlackArch Linux](https://blackarch.org) ([blackarch-site](https://github.com/BlackArch/blackarch-site)).
  Used as an index only. Brokkr is not affiliated with BlackArch, Kali Linux or Offensive Security.
- Packages: [Kali Linux](https://www.kali.org).
- Local AI: [Ollama](https://ollama.com).

Built by **SK7LD**: [github.com/skuldexter-web](https://github.com/skuldexter-web) · Instagram
[@s.k.7.l.d](https://instagram.com/s.k.7.l.d)

Released under the [MIT License](LICENSE). **For authorised security testing only.**
