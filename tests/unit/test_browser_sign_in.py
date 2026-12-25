"""Signing in by hand: an ordinary browser, read only after it is closed."""

import os
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from unittest import mock

from classes import account_manager as am
from classes.operation_result import OperationResult
from features import account_actions, browser_sign_in

COOKIE = (
    "_|WARNING:-DO-NOT-SHARE-THIS.--Sharing-this-will-allow-someone-to-log-in-as-you-"
    "and-to-steal-your-ROBUX-and-items.|_synthetic"
)


class ClosedBrowser:
    """A browser the person closes after a few checks."""

    pid = 0

    def __init__(self, checks=2):
        self.checks = checks

    def poll(self):
        self.checks -= 1
        return None if self.checks >= 0 else 0


class BrowserSignInTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.executable = os.path.join(folder, "browser.exe")
        open(self.executable, "wb").close()
        for patcher in (
            mock.patch.object(am, "get_data_dir", return_value=folder),
            mock.patch.object(am.RobloxAPI, "get_user_info_from_api", return_value=("alice", 42)),
            mock.patch.object(am.RobloxAPI, "validate_cookie", return_value=OperationResult.success()),
            mock.patch.object(am.requests, "get", side_effect=RuntimeError("offline")),
            mock.patch.object(browser_sign_in, "_POLL_SECONDS", 0),
        ):
            self.enterContext(patcher)
        self.popen = self.enterContext(
            mock.patch.object(browser_sign_in.subprocess, "Popen", return_value=ClosedBrowser())
        )
        self.manager = am.RobloxAccountManager()
        self.driver = mock.Mock()
        self.manager.setup_browser_driver = mock.Mock(side_effect=self.open_driver)
        self.set_cookies({"name": ".ROBLOSECURITY", "value": COOKIE, "domain": ".roblox.com"})

    def open_driver(self, *, profile_dir, **_options):
        self.driver._ram_profile_dir = profile_dir
        return OperationResult.success(data=self.driver)

    def set_cookies(self, *cookies):
        self.driver.execute_cdp_cmd.return_value = {"cookies": list(cookies)}

    def browser(self, key="chrome"):
        return {"key": key, "executable_path": self.executable}

    def profile(self):
        return self.manager.temp_profile_dir

    def test_the_browser_starts_without_any_automation(self):
        for key in ("chrome", "edge", "chromium", "firefox"):
            with self.subTest(browser=key):
                command = " ".join(browser_sign_in.build_command(self.browser(key), "profile", "url")).lower()
                for word in ("remote-debugging", "automation", "headless", "marionette", "webdriver"):
                    self.assertNotIn(word, command)

    def test_the_account_is_added_once_the_browser_is_closed(self):
        browser = ClosedBrowser(checks=3)
        self.popen.return_value = browser

        def open_driver(**options):
            self.assertLess(browser.checks, 0, "the profile was opened while the person was signing in")
            return self.open_driver(**options)
        self.manager.setup_browser_driver.side_effect = open_driver
        result = browser_sign_in.sign_in(self.manager, self.browser())
        self.assertTrue(result, result.message)
        self.assertEqual(self.manager.accounts["alice"]["cookie"], COOKIE)
        self.assertEqual(am.RobloxAccountManager().accounts["alice"]["cookie"], COOKIE)
        self.driver.get.assert_not_called()
        self.assertFalse(os.path.exists(self.profile()))

    def test_only_a_roblox_session_is_accepted(self):
        self.set_cookies(
            {"name": ".ROBLOSECURITY", "value": COOKIE, "domain": ".notroblox.com"},
            {"name": "other", "value": "private", "domain": ".roblox.com"},
        )
        result = browser_sign_in.sign_in(self.manager, self.browser())
        self.assertEqual(result.code, "SIGN_IN_NOT_COMPLETED")
        self.assertEqual(self.manager.accounts, {})
        self.assertFalse(os.path.exists(self.profile()))

    def test_signing_in_again_keeps_the_note_and_the_saved_password(self):
        self.manager.accounts["alice"] = {"cookie": "old", "password": "hunter2", "note": "main"}
        self.assertTrue(browser_sign_in.sign_in(self.manager, self.browser()))
        account = am.RobloxAccountManager().accounts["alice"]
        self.assertEqual((account["cookie"], account["password"], account["note"]), (COOKIE, "hunter2", "main"))

    def test_firefox_is_read_from_its_cookie_file(self):
        def start(_command):
            with closing(sqlite3.connect(os.path.join(self.profile(), "cookies.sqlite"))) as db:
                db.execute("CREATE TABLE moz_cookies (name TEXT, value TEXT, host TEXT)")
                db.execute("INSERT INTO moz_cookies VALUES ('.ROBLOSECURITY', 'wrong', '.example.com')")
                db.execute("INSERT INTO moz_cookies VALUES ('.ROBLOSECURITY', ?, '.roblox.com')", (COOKIE,))
                db.commit()
            return ClosedBrowser()
        self.popen.side_effect = start
        self.assertTrue(browser_sign_in.sign_in(self.manager, self.browser("firefox")))
        self.assertEqual(self.manager.accounts["alice"]["cookie"], COOKIE)
        self.manager.setup_browser_driver.assert_not_called()
        self.assertFalse(os.path.exists(self.profile()))

    def test_closing_the_app_closes_the_browser_and_deletes_the_profile(self):
        self.popen.return_value = ClosedBrowser(checks=1000)
        stop = threading.Event()
        stop.set()
        with mock.patch.object(browser_sign_in, "_stop_browser") as stop_browser:
            result = browser_sign_in.sign_in(self.manager, self.browser(), stop)
        self.assertEqual(result.code, "SIGN_IN_CANCELLED")
        stop_browser.assert_called_once_with(self.popen.return_value)
        self.assertFalse(os.path.exists(self.profile()))

    def test_a_browser_that_cannot_start_is_reported(self):
        self.popen.side_effect = OSError("blocked")
        self.assertEqual(browser_sign_in.sign_in(self.manager, self.browser()).code, "BROWSER_START_FAILED")
        missing = {"key": "chrome", "executable_path": "missing.exe"}
        self.assertEqual(browser_sign_in.sign_in(self.manager, missing).code, "BROWSER_NOT_FOUND")

    def test_a_locked_profile_is_deleted_on_a_later_try(self):
        profile = self.manager.create_temp_profile()
        real_cleanup, tries = self.manager.cleanup_temp_profile, []

        def cleanup(path):
            tries.append(path)
            if len(tries) == 3:
                real_cleanup(path)
        with mock.patch.object(self.manager, "cleanup_temp_profile", side_effect=cleanup), \
                mock.patch.object(browser_sign_in.time, "sleep"):
            browser_sign_in._delete_profile(self.manager, profile)
        self.assertEqual(len(tries), 3)
        self.assertFalse(os.path.exists(profile))

    def test_a_missing_browser_is_reported_without_starting_anything(self):
        failure = OperationResult.failure("CHROME_NOT_INSTALLED", "Not Found", "Not found.")
        done = mock.Mock()
        with mock.patch.object(account_actions, "get_browser_result", return_value=failure):
            self.assertFalse(account_actions.sign_in_with_browser(self.manager, threading.Event(), done))
        done.assert_called_once_with(False, failure)


if __name__ == "__main__":
    unittest.main()
