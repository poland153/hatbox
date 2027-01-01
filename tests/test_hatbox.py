"""Tests for the window and tray program. Everything it starts (the updater, notifications,
Claude Desktop itself) is replaced by a stand-in, so nothing on the system is touched.

    python3 tests/test_hatbox.py
"""
import os
import sys
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

box = Path(tempfile.mkdtemp(prefix="hatbox-test."))
stubs = box / "bin"
stubs.mkdir()
os.environ.update(QT_QPA_PLATFORM="offscreen", XDG_STATE_HOME=str(box / "state"), XDG_CONFIG_HOME=str(box / "config"),
                  XDG_RUNTIME_DIR=str(box), PATH=f"{stubs}:{os.environ['PATH']}", BOX=str(box))


def stub(name, text):
    (stubs / name).write_text("#!/usr/bin/bash\n" + text)
    (stubs / name).chmod(0o755)


stub("updater", 'echo "$1" >>"$BOX/ran"; source "$BOX/script"')
stub("rpm", '[[ -s $BOX/installed ]] && printf %s "$(<"$BOX/installed")"')
stub("pgrep", '[[ -e $BOX/running ]]')
stub("systemd-run", 'echo open >>"$BOX/ran"; touch "$BOX/running"')
stub("notify-send", 'trap "echo withdrawn >>$BOX/shown; exit 0" INT\n'
     'echo "${@: -2:1} | ${@: -1}" >>"$BOX/shown"\n'
     '[[ $* == *--action* ]] || exit 0\nwhile [[ ! -e $BOX/answer ]]; do sleep 0.02; done; cat "$BOX/answer"')

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import hatbox  # noqa: E402
from PySide6.QtCore import qInstallMessageHandler  # noqa: E402

hatbox.UPDATER = stubs / "updater"
qt = hatbox.QApplication([])
UPDATE = "echo installed=1.0; echo latest=2.0; echo size=1000000; echo update=yes"
CURRENT = "echo installed=2.0; echo latest=2.0; echo size=1000000; echo update=no"


def lines(name):
    return (box / name).read_text().splitlines() if (box / name).exists() else []


def wait(condition, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        qt.processEvents()
        if condition():
            return
        time.sleep(0.005)
    raise AssertionError("nothing happened in time")


class Hatbox(unittest.TestCase):
    def setUp(self):
        for name in ("ran", "shown", "answer", "running"):
            (box / name).unlink(missing_ok=True)
        hatbox.forget("skipped", "reminded", "last-error", "last-check")
        hatbox.AUTOSTART.unlink(missing_ok=True)
        (box / "installed").write_text("1.0")
        self.app = hatbox.App()

    def tearDown(self):
        self.app.withdraw_prompt()
        for process in self.app.findChildren(hatbox.QProcess):
            process.waitForFinished()   # or its last words end up in the next test
        self.app.window.hide()

    def check(self, script):
        (box / "script").write_text(script)
        self.app.check()
        wait(lambda: self.app.job is None)

    def update(self, script, until=lambda self: self.app.job is None):
        self.check(UPDATE)
        (box / "script").write_text(script)
        self.app.update()
        wait(lambda: until(self))

    def shown(self, count):
        wait(lambda: len(lines("shown")) >= count)
        return lines("shown")

    # Checking

    def test_up_to_date(self):
        self.check(CURRENT)
        self.assertEqual(self.app.view, "current")
        self.assertEqual(lines("shown"), [])

    def test_icon_says_whether_an_update_is_waiting(self):
        def showing():
            tray, window = self.app.tray.icon().pixmap(56, 56), self.app.window.picture.pixmap()
            self.assertEqual(tray.toImage(), window.toImage())
            return next(name for name in ("hatbox", "hatbox-update")
                        if hatbox.icon(name).pixmap(56, 56).toImage() == window.toImage())
        self.assertEqual(showing(), "hatbox")
        self.check(UPDATE)
        self.assertEqual(showing(), "hatbox-update")
        self.check(CURRENT)
        self.assertEqual(showing(), "hatbox")

    def test_installed_copy_finds_its_icons(self):
        """Installed, there is no icons folder beside hatbox.py. Looking in it anyway fills the system log."""
        said = []
        before = qInstallMessageHandler(lambda kind, where, text: said.append(text))
        try:
            with mock.patch.object(hatbox, "ICONS", (box / "no such folder", hatbox.HERE / "icons")):
                self.check(UPDATE)
                self.check(CURRENT)
                for name in ("hatbox", "hatbox-update"):
                    self.assertFalse(hatbox.icon(name).pixmap(22, 22).isNull())
        finally:
            qInstallMessageHandler(before)
        self.assertEqual(said, [])

    def test_offers_once_a_day(self):
        self.check(UPDATE)
        self.assertEqual(self.app.view, "available")
        self.assertIn("2.0 is available | You have 1.0.", self.shown(1)[0])
        (box / "answer").write_text("later")
        wait(lambda: self.app.prompt is None)
        self.check(UPDATE)
        self.assertEqual(len(lines("shown")), 1)
        hatbox.save("reminded", "2.0 2000-01-01")
        self.check(UPDATE)
        self.shown(2)

    def test_notification_opens_the_window(self):
        self.check(UPDATE)
        (box / "answer").write_text("show")
        wait(lambda: self.app.window.isVisible())
        self.assertEqual(lines("ran"), ["--status"] * len(lines("ran")))   # nothing was installed

    def test_skipped_version_stays_quiet_until_the_next(self):
        self.check(UPDATE)
        self.shown(1)
        self.app.skip()
        self.shown(2)
        self.assertEqual(lines("shown")[1], "withdrawn")
        self.check(UPDATE)
        self.assertEqual(len(lines("shown")), 2)
        self.check(UPDATE.replace("latest=2.0", "latest=3.0"))
        self.assertIn("3.0", self.shown(3)[2])

    def test_no_notification_while_the_window_is_open(self):
        self.app.checked = time.time()
        self.app.show()
        self.check(UPDATE)
        self.assertEqual(lines("shown"), [])

    def test_repository_change_is_passed_on(self):
        self.check("echo 'note=InRelease verifies again.'; " + CURRENT)
        self.assertIn("InRelease verifies again.", self.shown(1)[0])

    def test_offline_is_quiet_for_a_week(self):
        offline = "echo 'curl: (6) Could not resolve host' >&2; exit 6"
        self.check(offline)
        self.check(offline)
        self.assertEqual((self.app.view, lines("shown")), ("unknown", []))
        self.assertIn("internet connection", self.app.notice)
        os.utime(hatbox.STATE / "last-check", (time.time() - 8 * 86400,) * 2)
        self.check(offline)
        self.shown(1)

    def test_real_problems_are_reported_once(self):
        bad = "echo -e '\\e[31mError:\\e[0m Release is not signed by <someone>' >&2; exit 1"
        self.check(bad)
        self.assertIn("Release is not signed by &lt;someone&gt;.", self.shown(1)[0])
        self.check(bad)
        self.assertEqual(len(lines("shown")), 1)
        self.check(CURRENT)
        self.check(bad)
        self.shown(2)

    def test_not_installed_is_not_nagged_about(self):
        self.check(UPDATE.replace("installed=1.0", "installed='not installed'"))
        self.assertEqual((self.app.view, lines("shown")), ("available", []))
        self.assertEqual(self.app.window.update_button.text(), "Install")

    # Updating

    GOOD = ("echo step=password; echo step=download; echo step=convert; echo step=install; "
            "rm -f $BOX/running; printf 2.0 >$BOX/installed; echo done=2.0")

    def test_update_reopens_claude(self):
        (box / "running").touch()
        self.update(self.GOOD)
        self.assertEqual((self.app.view, self.app.installed), ("done", "2.0"))
        wait(lambda: lines("ran")[-1] == "open")

    def test_update_leaves_a_closed_claude_closed(self):
        self.update(self.GOOD)
        self.assertEqual(self.app.view, "done")
        self.assertNotIn("open", lines("ran"))

    def test_progress_follows_the_download(self):
        self.update("echo step=download; head -c 500000 /dev/zero >$BOX/deb; echo download=$BOX/deb; sleep 30",
                    lambda self: self.app.window.progress.value() == 500)
        self.assertEqual(self.app.window.progress.format(), "0 of 1 MB")
        self.app.cancel()
        wait(lambda: self.app.job is None)

    def test_cancel_stops_everything_it_started(self):
        self.update("echo step=download; sleep 987 & echo $! >$BOX/child; wait", lambda self: self.app.step == 1 and lines("child"))
        self.app.cancel()
        wait(lambda: self.app.job is None)
        self.assertEqual((self.app.view, self.app.notice), ("available", "Cancelled. Nothing was changed."))
        time.sleep(0.1)
        child = Path("/proc", lines("child")[0], "stat")
        self.assertTrue(not child.exists() or child.read_text().split()[2] == "Z")

    def test_no_cancelling_the_install_itself(self):
        self.update("echo step=install; sleep 0.5; printf 2.0 >$BOX/installed; echo done=2.0", lambda self: self.app.step == 3)
        self.assertFalse(self.app.window.cancel_button.isEnabled())
        self.app.cancel()
        wait(lambda: self.app.job is None)
        self.assertEqual(self.app.view, "done")

    def test_closing_the_password_window_is_not_a_failure(self):
        self.update("echo step=password; echo 'Error: the password window was closed' >&2; exit 1")
        self.assertEqual(self.app.view, "available")

    def test_failure_after_closing_claude_reopens_it(self):
        (box / "running").touch()
        self.update("echo step=install; rm $BOX/running; echo 'Error: installing the package failed' >&2; exit 1")
        self.assertEqual((self.app.view, self.app.notice), ("failed", "Installing the package failed."))
        self.assertTrue(self.app.window.isHidden())
        wait(lambda: lines("ran")[-1] == "open")

    # Settings and the rest of the window

    def test_says_which_version_it_is(self):
        recipe = (hatbox.HERE / "packaging" / "hatbox.spec").read_text()
        version = next(x.split()[1] for x in recipe.splitlines() if x.startswith("Version:"))
        self.assertTrue(self.app.window.about.text().startswith(f"Hatbox {version} is an <a href="))

    def test_login_checkbox(self):
        self.app.set_autostart(True)
        self.assertIn("--background", hatbox.AUTOSTART.read_text())
        self.assertTrue(self.app.stays())
        self.app.set_autostart(False)
        self.assertFalse(hatbox.AUTOSTART.exists())


if __name__ == "__main__":
    unittest.main()
