# <img src="icons/hatbox.svg" width="40" align="top" alt=""> Hatbox

Install Claude Desktop on Fedora, and keep it up to date.

Anthropic makes Claude Desktop for Linux as a Debian package only. Hatbox downloads that package
from Anthropic, checks its signature, converts it for Fedora on your computer and installs it.
When a new version comes out, it tells you.

**Hatbox is not associated with Anthropic or Fedora in any way.** Claude Desktop is proprietary
software with its own terms. No part of it is included here.

<img src="docs/window.png" width="520" alt="Hatbox showing that an update is available, with the four steps it will take">

## Install

You need Fedora 44 or 45 on an Intel or AMD (x86_64) computer.

1. Download the `.rpm` file from the [latest release](https://github.com/poland153/hatbox/releases/latest).
2. Open it with Discover or GNOME Software and install it, or run `sudo dnf install ./hatbox-*.rpm`.
3. Open **Hatbox** from your app menu and click **Install**.

Hatbox keeps Claude Desktop up to date, but not itself yet: for a new version of Hatbox, download
it from the releases page again.

## What it does on your computer

- **It verifies what it downloads.** The package has to match a checksum in Anthropic's package
  index, and that index has to be signed with Anthropic's key. The key's fingerprint is written into
  Hatbox. If anything doesn't match, or the index has expired, it stops.
- **It uses your password for one thing.** Downloading and converting run as you. Only
  [`install-helper`](install-helper) runs as root. It accepts nothing but a `claude-desktop` package
  with no install scripts and no files outside Claude Desktop's own places.
- **It closes Claude Desktop to update it,** then opens it again. The window says so first.
- **It connects only to `downloads.claude.ai`,** when you open it and every 4 hours while it runs. It
  collects nothing.

## Good to know

- Fedora Atomic desktops (Silverblue, Kinoite) and ARM computers aren't supported.
- It is used on Fedora 45 with KDE Plasma. It hasn't been tested on GNOME, which hides tray icons
  unless you add an extension; notifications don't depend on the tray.
- Opening `.mcpb`, `.dxt` and `.skill` files from the file manager isn't set up on Fedora.
- Problems with Hatbox belong in [this project's issues](https://github.com/poland153/hatbox/issues),
  not with Anthropic. If an update fails, include the log: **Show log** in the window.

## In a terminal

`update-claude-desktop` does the same without the window. `update-claude-desktop --check` only says
whether there is a new version.

## Remove

`sudo dnf remove hatbox` removes Hatbox and leaves Claude Desktop installed. To remove that too, run
`sudo dnf remove claude-desktop`. If "Start at login" was on, also delete
`~/.config/autostart/hatbox.desktop`.

## Working on it

| File | What it does |
|---|---|
| `hatbox.py` | The window, tray icon and notifications (Python, Qt) |
| `update-claude-desktop` | Downloads, verifies and converts, as the ordinary user |
| `install-helper` | The only part that runs as root |
| `packaging/`, `Makefile` | The Fedora package |
| `tests/` | Tests, with stand-ins for everything the window starts |

Run it from a copy of this repository with `./hatbox.py`, once you have
`python3-pyside6 alien rpm-build libnotify polkit`. `make check` runs the tests, and `make rpm` builds
the package in `dist/`.

## Licence

[MIT](LICENSE), for Hatbox itself. Claude and Claude Desktop belong to Anthropic, and Fedora is a
trademark of Red Hat.
