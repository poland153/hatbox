#!/usr/bin/python3
"""Window and tray icon for keeping Claude Desktop up to date on Fedora.

Not associated with Anthropic or Fedora. update-claude-desktop does the work (verify, convert,
install); this shows what it is about to do, what it is doing, and when there is something new.

    hatbox.py                open the window
    hatbox.py --background   start in the tray; this is what runs at login
"""
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import date
from html import escape
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPalette, QPen
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QMenu,
                               QPlainTextEdit, QProgressBar, QPushButton, QSystemTrayIcon,
                               QVBoxLayout, QWidget)

APP_ID = "hatbox"
APP_NAME = "Hatbox"
HOMEPAGE = "https://github.com/poland153/hatbox"
HERE = Path(__file__).resolve().parent
UPDATER = HERE / "update-claude-desktop"
ICONS = (HERE / "icons", Path("/usr/share/icons/hicolor/scalable/apps"))   # in a copy of the repository, and installed
STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "update-claude-desktop"
AUTOSTART = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{APP_ID}.desktop"

CHECK_EVERY = 4 * 3600   # seconds between checks that worked
RETRY_EVERY = 10 * 60    # and after one that didn't
STALE_DAYS = 7           # how long checks may fail for want of a network before saying so
NOT_INSTALLED = "not installed"


# --- Small helpers ----------------------------------------------------------------------

def saved(name):
    try:
        return (STATE / name).read_text().strip()
    except OSError:
        return ""


def save(name, text):
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / name).write_text(text + "\n")


def forget(*names):
    for name in names:
        (STATE / name).unlink(missing_ok=True)


def own_version():
    """make install puts it in a file; a copy of the repository has it in the package's recipe."""
    for file, before in ((HERE / "version", ""), (HERE / "packaging" / "hatbox.spec", "Version:")):
        try:
            return next(x for x in file.read_text().splitlines() if x.startswith(before)).removeprefix(before).strip()
        except (OSError, StopIteration):
            pass
    return ""


def icon(name):
    """From the desktop's icon theme. Without one that has it, straight from the file."""
    if QIcon.hasThemeIcon(name):
        return QIcon.fromTheme(name)
    return QIcon(next((str(file) for folder in ICONS if (file := folder / f"{name}.svg").exists()), ""))


def claude_running():
    return subprocess.run(["pgrep", "-f", "^/usr/lib/claude-desktop/claude-desktop"],
                          stdout=subprocess.DEVNULL).returncode == 0


def installed_version():
    r = subprocess.run(["rpm", "-q", "--qf", "%{VERSION}", "claude-desktop"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else NOT_INSTALLED


def open_claude():
    """Start Claude Desktop in a unit of its own, so it outlives this program. If it is already
    running, starting it again brings its window forward."""
    QProcess.startDetached("systemd-run", ["--user", "--collect", "--quiet", "--slice=app.slice",
                                           "--property=ExitType=cgroup",
                                           f"--unit=app-com.anthropic.Claude@hatbox{time.time_ns()}.service",
                                           "claude-desktop"])


def ago(then):
    minutes = int((time.time() - then) / 60)
    if minutes < 1:
        return "just now"
    if minutes < 60:
        return f"{minutes} minute{'s' * (minutes > 1)} ago"
    hours = minutes // 60
    return f"{hours} hour{'s' * (hours > 1)} ago"


class Job(QObject):
    """One run of update-claude-desktop: its key=value lines as signals, the rest as a log."""
    event = Signal(str, str)
    finished = Signal(int)

    def __init__(self, mode, parent):
        super().__init__(parent)
        self.log = ""
        self._partial = ""
        self.process = QProcess(self)
        # A session of its own, so that cancelling stops curl and rpmbuild along with it.
        self.process.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        self.process.readyReadStandardOutput.connect(self._events)
        self.process.readyReadStandardError.connect(self._log)
        self.process.finished.connect(self._done)
        self.process.errorOccurred.connect(self._error)
        self.process.start(str(UPDATER), [mode])

    def _events(self):
        self._partial += bytes(self.process.readAllStandardOutput()).decode(errors="replace")
        *lines, self._partial = self._partial.split("\n")
        for line in lines:
            key, _, value = line.partition("=")
            self.event.emit(key, value)

    def _log(self):
        text = bytes(self.process.readAllStandardError()).decode(errors="replace")
        for code in ("\x1b[0m", "\x1b[1m", "\x1b[31m", "\x1b[33m", "\x1b[36m"):
            text = text.replace(code, "")
        self.log += text

    def _done(self, code, status):
        self._events()
        self._log()
        self.finished.emit(code if status == QProcess.ExitStatus.NormalExit else -1)

    def _error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.log += f"Error: could not start {UPDATER}\n"
            self.finished.emit(1)

    def cancel(self):
        if self.process.processId():
            try:
                os.killpg(self.process.processId(), signal.SIGTERM)
            except ProcessLookupError:
                pass

    def reason(self):
        """The last error, in words that make sense outside a terminal."""
        lines = [x for x in self.log.splitlines() if x.startswith(("Error:", "curl:"))]
        if not lines:
            return "It stopped without saying why. The log may help."
        text = lines[-1]
        if text.startswith("curl: (22)"):
            return "Anthropic's server answered with an error: " + text.rpartition("error: ")[2]
        if text.startswith("curl:"):
            return "Couldn't reach Anthropic's server. Check your internet connection."
        text = text.removeprefix("Error:").strip()
        return text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")


# --- Window -----------------------------------------------------------------------------

class Marker(QWidget):
    """The circle in front of a step: its number, a spinner, a tick or a cross."""

    def __init__(self, number):
        super().__init__()
        self.number, self.state, self.angle = number, "waiting", 0
        self.setFixedSize(26, 26)
        self.timer = QTimer(self, interval=40, timeout=self._spin)

    def set_state(self, state):
        self.state = state
        self.timer.start() if state == "active" else self.timer.stop()
        self.update()

    def _spin(self):
        self.angle = (self.angle + 10) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        text, accent = self.palette().color(QPalette.ColorRole.WindowText), self.palette().color(QPalette.ColorRole.Highlight)
        ring = QRectF(3, 3, 20, 20)
        faint = QColor(text)
        faint.setAlphaF(0.35)
        if self.state in ("done", "failed"):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(accent if self.state == "done" else QColor("#c0392b"))
            p.drawEllipse(ring)
            p.setPen(QPen(QColor("white"), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            if self.state == "done":
                p.drawPolyline([QRectF(8.5, 13, 0, 0).topLeft(), QRectF(11.8, 16.4, 0, 0).topLeft(), QRectF(17.8, 9.8, 0, 0).topLeft()])
            else:
                p.drawLine(9, 9, 17, 17)
                p.drawLine(17, 9, 9, 17)
            return
        p.setPen(QPen(faint, 1.5))
        p.drawEllipse(ring)
        if self.state == "active":
            p.setPen(QPen(accent, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawArc(ring, -self.angle * 16, 100 * 16)
        p.setPen(text)
        font = QFont(self.font())
        font.setPointSizeF(font.pointSizeF() * 0.85)
        p.setFont(font)
        p.drawText(ring, Qt.AlignmentFlag.AlignCenter, str(self.number))


class Step(QWidget):
    def __init__(self, number):
        super().__init__()
        self.marker, self.title, self.detail = Marker(number), QLabel(), Window.small(QLabel())
        for label in (self.title, self.detail):
            label.setWordWrap(True)
        words = QVBoxLayout(spacing=1)
        words.addWidget(self.title)
        words.addWidget(self.detail)
        row = QHBoxLayout(self, spacing=10)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.marker, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(words, 1)

    def set(self, title, detail, state="waiting"):
        self.title.setText(title)
        self.detail.setText(detail)
        self.marker.set_state(state)
        font = self.title.font()
        font.setBold(state == "active")
        self.title.setFont(font)


class Window(QWidget):
    """Draws whatever state App is in; every decision is App's."""

    @staticmethod
    def small(label):
        font = label.font()
        font.setPointSizeF(font.pointSizeF() * 0.92)
        label.setFont(font)
        palette = label.palette()
        color = palette.color(QPalette.ColorRole.WindowText)
        color.setAlphaF(0.72)
        palette.setColor(QPalette.ColorRole.WindowText, color)
        label.setPalette(palette)
        return label

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(icon(APP_ID))

        self.picture = QLabel()
        self.title, self.subtitle = QLabel(), QLabel()
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * 1.35)
        font.setBold(True)
        self.title.setFont(font)
        for label in (self.title, self.subtitle):
            label.setWordWrap(True)
        words = QVBoxLayout(spacing=2)
        words.addStretch()
        words.addWidget(self.title)
        words.addWidget(self.subtitle)
        words.addStretch()
        header = QHBoxLayout(spacing=16)
        header.addWidget(self.picture)
        header.addLayout(words, 1)

        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setFrameShape(QFrame.Shape.StyledPanel)
        self.notice.setMargin(10)

        self.heading = QLabel()
        font = self.heading.font()
        font.setBold(True)
        self.heading.setFont(font)
        self.steps = [Step(n) for n in (1, 2, 3, 4)]
        self.plan = QFrame()
        plan = QVBoxLayout(self.plan, spacing=11)
        plan.setContentsMargins(0, 0, 0, 0)
        plan.addWidget(self.heading)
        for step in self.steps:
            plan.addWidget(step)
        self.progress = QProgressBar()

        self.not_now = QPushButton("Not now")
        menu = QMenu(self)
        menu.addAction("Remind me tomorrow", app.remind_tomorrow)
        menu.addAction("Skip this version", app.skip)
        self.not_now.setMenu(menu)
        self.log_button = QPushButton("Show log", clicked=self.show_log)
        self.check_button = QPushButton("Check again", clicked=app.check)
        self.cancel_button = QPushButton("Cancel", clicked=app.cancel)
        self.open_button = QPushButton("Open Claude", clicked=app.open_claude)
        self.update_button = QPushButton("Update", clicked=app.update)
        buttons = QHBoxLayout()
        for button in (self.not_now, self.log_button, self.check_button):
            buttons.addWidget(button)
        buttons.addStretch()
        for button in (self.cancel_button, self.open_button, self.update_button):
            buttons.addWidget(button)

        line = QFrame(frameShape=QFrame.Shape.HLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        self.autostart = QCheckBox("Start at login and tell me about updates")
        self.autostart.setChecked(AUTOSTART.exists())
        self.autostart.toggled.connect(app.set_autostart)
        self.tray = QCheckBox("Show an icon in the system tray")
        self.tray.setChecked(app.settings.value("tray", True, bool))
        self.tray.toggled.connect(app.set_tray)
        name = f"{APP_NAME} {own_version()}".strip()
        self.about = self.small(QLabel(f'{name} is an <a href="{HOMEPAGE}">open source project</a>, not associated with Anthropic or Fedora.'))
        self.about.setWordWrap(True)
        self.about.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
        self.about.setOpenExternalLinks(True)

        everything = QVBoxLayout(self, spacing=16)
        everything.setContentsMargins(22, 22, 22, 16)
        everything.addLayout(header)
        everything.addWidget(self.notice)
        everything.addWidget(self.plan)
        everything.addWidget(self.progress)
        everything.addLayout(buttons)
        everything.addStretch()
        everything.addWidget(line)
        bottom = QVBoxLayout(spacing=4)
        bottom.addWidget(self.autostart)
        bottom.addWidget(self.tray)
        bottom.addSpacing(4)
        bottom.addWidget(self.about)
        everything.addLayout(bottom)
        self.setFixedWidth(520)

    def draw(self):
        a = self.app
        have, new = a.installed, a.latest
        fresh = have == NOT_INSTALLED
        view = a.view
        what = "Install" if fresh else "Update"

        title, subtitle = {
            "checking": ("Checking for updates…", "" if fresh else f"You have version {have}."),
            "current": ("Claude Desktop is up to date", f"Version {have}, checked {ago(a.checked)}."),
            "unknown": ("Claude Desktop isn't installed" if fresh else "Claude Desktop", "" if fresh else f"Version {have} is installed."),
            "available": (("Claude Desktop isn't installed yet", f"The latest version is {new}.") if fresh else
                          (f"Claude Desktop {new} is available", f"You have version {have}.")),
            "updating": (f"Installing Claude Desktop {new}" if fresh else f"Updating to {new}",
                         "Installing now. This only takes a moment." if a.step == 3 else
                         "You can keep using Claude until the last step." if a.was_running else "This runs by itself once you've entered your password."),
            "done": (f"Claude Desktop {have} is installed", "Everything went well."),
            "failed": ("The installation didn't finish" if fresh else "The update didn't finish",
                       "" if fresh else f"Version {have} is still installed."),
        }[view]
        self.picture.setPixmap(a.status_icon().pixmap(56, 56))
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.subtitle.setVisible(bool(subtitle))
        self.notice.setText(a.notice)
        self.notice.setVisible(bool(a.notice))

        planned = view in ("available", "updating", "failed")
        self.plan.setVisible(planned)
        if planned:
            self.heading.setText(f"What happens when you click {what}")
            self.heading.setVisible(view == "available")
            running = a.was_running if view != "available" else claude_running()
            size = f"{a.size / 1e6:.0f} MB. " if a.size else ""
            texts = [
                ("Asks for your password", "Once, right away. Fedora needs it to install software."),
                (f"Downloads version {new} from Anthropic", size + "Its signature is checked, so you know it's genuine."),
                ("Converts it for Fedora", "Anthropic only makes a Debian package. This usually takes under a minute."),
                ("Closes Claude, installs the update and opens Claude again",
                 "Finish what's running in Claude first, such as a Claude Code session.") if running else
                ("Installs it", "Claude isn't open, so nothing gets interrupted."),
            ]
            for n, (step, text) in enumerate(zip(self.steps, texts)):
                state = "waiting"
                if view != "available" and a.step is not None:
                    state = "done" if n < a.step else "waiting" if n > a.step else "active" if view == "updating" else "failed"
                step.set(*text, state)

        self.progress.setVisible(view == "updating" and a.step in (1, 2, 3))
        self.not_now.setVisible(view == "available" and not fresh)
        self.log_button.setVisible(view == "failed")
        self.check_button.setVisible(view in ("checking", "current", "unknown", "done"))
        self.check_button.setEnabled(view != "checking")
        self.cancel_button.setVisible(view == "updating")
        self.cancel_button.setEnabled(a.step != 3)
        self.open_button.setVisible(not fresh and view != "updating")
        self.update_button.setVisible(view in ("available", "failed"))
        self.update_button.setText("Try again" if view == "failed" else what)
        self.update_button.setDefault(view in ("available", "failed"))
        self.open_button.setDefault(view not in ("available", "failed"))
        self.fit()

    def fit(self):
        self.layout().activate()
        self.setFixedHeight(max(self.layout().totalHeightForWidth(self.width()), self.layout().totalMinimumSize().height()))

    def show_log(self):
        box = QDialog(self)
        box.setWindowTitle("Update log")
        text = QPlainTextEdit(self.app.log)
        text.setReadOnly(True)
        text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        copy = QPushButton("Copy", clicked=lambda: QApplication.clipboard().setText(self.app.log))
        close = QPushButton("Close", clicked=box.accept)
        row = QHBoxLayout()
        row.addWidget(copy)
        row.addStretch()
        row.addWidget(close)
        layout = QVBoxLayout(box)
        layout.addWidget(text)
        layout.addLayout(row)
        box.resize(700, 380)
        box.open()

    def closeEvent(self, event):
        # Closing the window leaves the tray icon and the login checks running.
        if self.app.stays():
            event.ignore()
            self.hide()
        else:
            event.accept()
            QApplication.quit()


# --- The program ------------------------------------------------------------------------

class App(QObject):
    """view is what the window shows:
    checking, current, unknown (couldn't check), available, updating, done, failed."""

    STEPS = {"password": 0, "download": 1, "convert": 2, "install": 3}

    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP_ID, APP_ID)
        self.view, self.notice, self.log = "unknown", "", ""
        self.installed, self.latest, self.size = installed_version(), "", 0
        self.checked = self.tried = 0.0    # last check that worked, last one at all
        self.job = self.prompt = None
        self.step, self.download, self.was_running, self.cancelled = None, None, False, False

        self.tray = QSystemTrayIcon(icon(APP_ID), self)
        self.tray_menu = QMenu()
        self.tray_status = self.tray_menu.addAction("")
        self.tray_status.setEnabled(False)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction("Open Claude Desktop", self.open_claude)
        self.tray_action = QAction(self.tray_menu)
        self.tray_action.triggered.connect(self.show)
        self.tray_menu.addAction(self.tray_action)
        self.tray_menu.addAction("Check for updates", self.check)
        self.tray_menu.addSeparator()
        self.tray_quit = self.tray_menu.addAction("Quit", QApplication.quit)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self.tray_clicked)

        self.window = Window(self)
        self.set_tray(self.settings.value("tray", True, bool))
        self.poll = QTimer(self, interval=300, timeout=self.follow_download)
        # Compares clock times, so that hours spent suspended count too.
        QTimer(self, interval=60_000, timeout=self.check_if_due).start()
        self.draw()

    # What is on screen

    def status_icon(self):
        return icon(f"{APP_ID}-update" if self.view == "available" else APP_ID)

    def draw(self):
        self.window.draw()
        waiting = self.view == "available"
        self.tray.setIcon(self.status_icon())
        status = {"available": f"Claude Desktop {self.latest} is available", "updating": "Updating Claude Desktop…",
                  "checking": "Checking for updates…", "failed": "The last update didn't finish",
                  "unknown": "Couldn't check for updates" if self.tried else "Not checked yet"}.get(self.view, f"Claude Desktop {self.installed} is up to date")
        self.tray.setToolTip(status)
        self.tray_status.setText(status)
        self.tray_action.setText("See the update…" if waiting else "Show window")
        self.tray_quit.setEnabled(self.view != "updating")

    def show(self):
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        if self.view not in ("updating", "failed", "checking") and time.time() - self.checked > 60:
            self.check()

    def tray_clicked(self, why):
        if why == QSystemTrayIcon.ActivationReason.Trigger:
            self.window.hide() if self.window.isActiveWindow() else self.show()

    def stays(self):
        return self.view == "updating" or self.tray.isVisible() or AUTOSTART.exists()

    def open_claude(self):
        open_claude()

    # Settings

    def set_tray(self, on):
        self.settings.setValue("tray", on)
        self.tray.setVisible(on and QSystemTrayIcon.isSystemTrayAvailable())

    def set_autostart(self, on):
        if on:
            AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
            AUTOSTART.write_text(f"[Desktop Entry]\nType=Application\nName={APP_NAME}\nIcon={APP_ID}\n"
                                 f'Exec="{shutil.which(APP_ID) or Path(__file__).resolve()}" --background\n')
        else:
            AUTOSTART.unlink(missing_ok=True)

    # Checking

    def check_if_due(self):
        wait = CHECK_EVERY if self.checked and self.checked == self.tried else RETRY_EVERY
        if self.view != "updating" and time.time() - self.tried >= wait:
            self.check()
        elif self.window.isVisible() and self.view == "current":
            self.window.draw()   # "checked 5 minutes ago"

    def check(self):
        if self.job:
            return
        self.found, self.notice = {}, ""
        # A failed update stays on screen until it is tried again or a new check is asked for.
        self.view = "checking"
        self.job = Job("--status", self)
        self.job.event.connect(self.check_event)
        self.job.finished.connect(self.check_done)
        self.draw()

    def check_event(self, key, value):
        if key == "note":   # the updater says this only once, so it has to be passed on
            self.notify("Claude Desktop's repository changed", value)
        self.found[key] = value

    def check_done(self, code):
        job, self.job = self.job, None
        self.tried = time.time()
        if code != 0:
            self.view, self.notice = "unknown", "Couldn't check for updates. " + job.reason()
            self.installed = installed_version()
            self.draw()
            self.report_failure(code, job.reason())
            return
        self.checked = self.tried
        save("last-check", time.strftime("%F %T"))
        forget("last-error")
        self.installed, self.latest = self.found.get("installed", self.installed), self.found.get("latest", "")
        self.size = int(self.found.get("size") or 0)
        self.view = "available" if self.found.get("update") == "yes" else "current"
        if self.view == "current":
            forget("skipped", "reminded")
            self.withdraw_prompt()
        self.draw()
        if self.view == "available" and not self.window.isVisible():
            self.offer()

    def report_failure(self, code, reason):
        """1 is the updater refusing something and 22 the server answering with an error: both
        mean something changed. Anything else is a connection problem, normal right after login
        or resume, so it only counts once it has gone on for days. Say each thing once."""
        if code not in (1, 22):
            try:
                last = (STATE / "last-check").stat().st_mtime
            except OSError:
                save("last-check", "never")
                return
            if time.time() - last < STALE_DAYS * 86400:
                return
        if saved("last-error") != reason and not self.window.isVisible():
            save("last-error", reason)
            self.notify("Can't check for Claude Desktop updates", reason)

    # Notifications

    def notify(self, title, body, *actions):
        process = QProcess(self)
        process.start("notify-send", [f"--app-name={APP_NAME}", f"--icon={APP_ID}", "--expire-time=0",
                                      f"--hint=string:desktop-entry:{APP_ID}", *actions, "--", title, escape(body, quote=False)])
        return process

    def offer(self):
        """Mention an update once a day, until it is installed or skipped."""
        today = f"{self.latest} {date.today()}"
        if self.prompt or self.installed == NOT_INSTALLED or saved("skipped") == self.latest or saved("reminded") == today:
            return
        self.prompt = self.notify(f"Claude Desktop {self.latest} is available",
                                  f"You have {self.installed}. Nothing changes until you say so.",
                                  "--action=show=See what happens", "--action=later=Remind me tomorrow")
        self.prompt.finished.connect(lambda code, _: self.answered(code, today))

    def answered(self, code, today):
        if not self.prompt:
            return
        answer = bytes(self.prompt.readAllStandardOutput()).decode().strip()
        self.prompt = None
        if code == 0:
            save("reminded", today)
            if answer == "show":
                self.show()

    def withdraw_prompt(self):
        prompt, self.prompt = self.prompt, None
        if prompt and prompt.processId():
            os.kill(prompt.processId(), signal.SIGINT)   # notify-send then closes its notification

    def remind_tomorrow(self):
        save("reminded", f"{self.latest} {date.today()}")
        self.withdraw_prompt()
        self.window.close()

    def skip(self):
        save("skipped", self.latest)
        self.withdraw_prompt()
        self.window.close()

    # Updating

    def update(self):
        if self.job:
            return
        self.withdraw_prompt()
        self.view, self.notice, self.step, self.cancelled = "updating", "", 0, False
        self.was_running = claude_running()
        self.job = Job("--gui", self)
        self.job.event.connect(self.update_event)
        self.job.finished.connect(self.update_done)
        self.draw()

    def update_event(self, key, value):
        if key == "step":
            self.step, self.download = self.STEPS.get(value, self.step), None
            self.poll.stop()
            self.window.progress.setRange(0, 0)
            self.window.progress.setFormat("")
            self.draw()
        elif key == "download":
            self.download = Path(value)
            self.poll.start()
        elif key == "latest":
            self.latest = value
        elif key == "size":
            self.size = int(value or 0)
        elif key == "done":
            self.installed = value

    def follow_download(self):
        try:
            done = self.download.stat().st_size
        except (OSError, AttributeError):
            return
        if self.size:
            self.window.progress.setRange(0, 1000)
            self.window.progress.setValue(min(1000, done * 1000 // self.size))
            self.window.progress.setFormat(f"{done / 1e6:.0f} of {self.size / 1e6:.0f} MB")

    def cancel(self):
        if self.job and self.step != 3:
            self.cancelled = True
            self.job.cancel()

    def update_done(self, code):
        job, self.job = self.job, None
        self.poll.stop()
        self.log = job.log
        self.installed = installed_version()
        reopened = self.was_running and not claude_running()
        if reopened:
            self.open_claude()
        if code == 0:
            self.view = "done"
            self.checked = self.tried = time.time()
            forget("skipped", "reminded")
            self.notice = "Claude is opening again." if reopened else ""
            if not self.window.isVisible():
                self.notify(f"Claude Desktop {self.installed} is installed", "The update went well.")
        elif self.cancelled or "the password window was closed" in job.log:
            self.view, self.step = "available", None
            self.notice = "Cancelled. Nothing was changed."
        else:
            self.view, self.notice = "failed", job.reason()
            if not self.window.isVisible():
                self.notify("The Claude Desktop update didn't finish", self.notice)
        self.draw()


def main():
    background = "--background" in sys.argv[1:]
    QApplication.setApplicationName(APP_ID)
    QApplication.setApplicationDisplayName(APP_NAME)
    QApplication.setDesktopFileName(APP_ID)
    qt = QApplication(sys.argv[:1])
    qt.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    # One copy at a time: a second one asks the first to show its window. The token lets
    # Wayland accept that as the user's own click.
    address = f"{os.environ['XDG_RUNTIME_DIR']}/{APP_ID}"
    socket = QLocalSocket()
    socket.connectToServer(address)
    if socket.waitForConnected(500):
        if not background:
            socket.write(("show " + os.environ.get("XDG_ACTIVATION_TOKEN", "")).encode())
            socket.waitForBytesWritten(500)
        return 0
    QLocalServer.removeServer(address)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(address)

    app = App()

    def asked():
        client = server.nextPendingConnection()

        def read():
            command, _, token = bytes(client.readAll()).decode(errors="replace").partition(" ")
            if command == "show":
                if token:
                    os.environ["XDG_ACTIVATION_TOKEN"] = token
                app.show()
            client.deleteLater()
        client.readyRead.connect(read)
        if client.bytesAvailable():
            read()
    server.newConnection.connect(asked)

    if background:
        QTimer.singleShot(60_000, app.check)   # let the network come up first
    else:
        app.show()
    return qt.exec()


if __name__ == "__main__":
    sys.exit(main())
