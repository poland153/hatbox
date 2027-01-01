# <img src="icons/hatbox.svg" width="40" align="top" alt=""> Hatbox

Install Claude Desktop on Fedora, and keep it up to date.

Anthropic makes Claude Desktop for Linux as a Debian package only. Hatbox downloads that package
from Anthropic, checks its signature, converts it for Fedora on your computer and installs it.
While it runs, it tells you when a new version comes out.

**Hatbox is an open source project, not associated with Anthropic or Fedora.** Claude Desktop is
proprietary software with its own terms. No part of it is included here.

<img src="docs/window.png" width="520" alt="Hatbox showing that an update is available, with the four steps it will take">

## Install

You need Fedora 44 or 45 on an Intel or AMD (x86_64) computer.

1. Download the `.rpm` file from the [latest release](https://github.com/poland153/hatbox/releases/latest).
2. In a terminal, in the folder you downloaded it to, run `sudo dnf install ./hatbox-*.rpm`.
3. Open **Hatbox** from your app menu and click **Install**.
4. Tick **Start at login and tell me about updates**. Without it, Hatbox only looks for new versions
   while you have it open or in the tray, and it is gone after a restart.

You only download it once. New versions of Hatbox itself come with your other updates, in Discover,
GNOME Software or `dnf upgrade`.

## What it does on your computer

- **It verifies what it downloads.** The package has to match a checksum in Anthropic's package
  index, and that index has to be signed with Anthropic's key. The key's fingerprint is written into
  Hatbox. If anything doesn't match, or the index has expired, it stops.
- **It uses your password for one thing.** Downloading and converting run as you. Only
  [`install-helper`](install-helper) runs as root. It accepts nothing but a `claude-desktop` package
  with no install scripts, and with files only in the few folders Claude Desktop uses.
- **It closes Claude Desktop to update it,** then opens it again. The window says so first.
- **It connects only to `downloads.claude.ai`,** when you open it and every 4 hours while it runs, or
  every 10 minutes after a check that failed. It collects nothing.
- **It adds a software source for its own updates,** `poland153.github.io/hatbox`, which Fedora's
  updater checks along with the others. Fedora only accepts updates signed with Hatbox's key.

## Good to know

- Fedora Atomic desktops (Silverblue, Kinoite) and ARM computers aren't supported.
- This is an early version. It is used on Fedora 45 with KDE Plasma. On Fedora 44, Hatbox itself has
  been installed, but nobody has reported installing Claude Desktop with it yet.
- It hasn't been tested on GNOME, which hides tray icons unless you add an extension. Notifications
  don't need the tray, but without it Hatbox only keeps running if **Start at login** is ticked.
- Installing Hatbox by opening the file in Discover or GNOME Software hasn't been tested either.
- Opening `.mcpb`, `.dxt` and `.skill` files from the file manager isn't set up on Fedora.
- Problems with Hatbox belong in [this project's issues](https://github.com/poland153/hatbox/issues),
  not with Anthropic. If an update fails, include the log: **Show log** in the window. Issues are
  public and the log can contain your username, so read it before you post it.

## In a terminal

`update-claude-desktop` installs or updates without the window. It closes Claude Desktop too, but
doesn't open it again, and it can't run from a terminal inside Claude Desktop.
`update-claude-desktop --check` only says whether there is a new version.

## Remove

`sudo dnf remove hatbox` removes Hatbox and its software source, and leaves Claude Desktop installed.
To remove that too, run `sudo dnf remove claude-desktop`.

These stay in your home folder, and you can delete them:

- `~/.config/autostart/hatbox.desktop`, if **Start at login** was ticked
- `~/.config/hatbox` and `~/.local/state/update-claude-desktop`, its settings and notes
- `~/.cache/update-claude-desktop`, a download kept after an update that failed

## Working on it

| File | What it does |
|---|---|
| `hatbox.py` | The window, tray icon and notifications (Python, Qt) |
| `update-claude-desktop` | Downloads, verifies and converts, as the ordinary user |
| `install-helper` | The only part that runs as root |
| `packaging/`, `Makefile` | The Fedora package, and the software source for its updates |
| `tests/` | Tests of the window, and of the way updates to Hatbox arrive |

Run it from a copy of this repository with `./hatbox.py`, once you have
`python3-pyside6 alien rpm-build libnotify polkit`. `make check` runs the tests.

`make rpm` builds the package in `dist/`. `sudo dnf builddep packaging/hatbox.spec` installs what that
needs.

## License

Hatbox was created by [poland153](https://github.com/poland153) and is under the [MIT license](LICENSE).
Claude and Claude Desktop belong to Anthropic, and Fedora is a trademark of Red Hat.
