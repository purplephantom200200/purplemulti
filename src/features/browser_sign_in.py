"""
features/browser_sign_in.py
Sign in to Roblox by hand in an ordinary browser window.

Nothing drives or inspects the page while the person signs in: the browser is
started like any other program, on a new empty profile. Once they close it, the
profile is read for the Roblox session, then deleted.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

import psutil

from classes.operation_result import OperationResult

SIGN_IN_URL = "https://www.roblox.com/login"
COOKIE_NAME = ".ROBLOSECURITY"
COOKIE_DOMAIN = "roblox.com"
_POLL_SECONDS = 0.5


def build_command(browser: dict, profile_dir: str, url: str) -> list[str]:
    executable = str(browser["executable_path"])
    if browser.get("key") == "firefox":
        # Without -wait-for-browser, firefox.exe is a launcher that exits at once.
        return [executable, "-no-remote", "-wait-for-browser", "-profile", profile_dir, url]
    return [
        executable,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",  # closing the window must end the process
        url,
    ]


def _is_roblox_domain(domain: str) -> bool:
    domain = str(domain or "").lstrip(".").lower()
    return domain == COOKIE_DOMAIN or domain.endswith("." + COOKIE_DOMAIN)


def _stop_browser(process: subprocess.Popen) -> None:
    # Only the browser started here: its own process and the children of that process.
    try:
        family = psutil.Process(process.pid).children(recursive=True)
    except psutil.Error:
        family = []
    for child in family:
        try:
            child.kill()
        except psutil.Error:
            pass
    try:
        process.kill()
        process.wait(5)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _delete_profile(manager, profile_dir: str) -> None:
    # The profile holds a signed-in session, and a closing browser can keep files locked briefly.
    for _attempt in range(20):
        manager.cleanup_temp_profile(profile_dir)
        if not os.path.exists(profile_dir):
            return
        time.sleep(0.25)
    print(f"[WARNING] The temporary browser profile could not be deleted: {profile_dir}")


def _read_firefox_cookie(profile_dir: str) -> str:
    database = Path(profile_dir) / "cookies.sqlite"
    if not database.is_file():
        return ""
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=5)) as connection:
        rows = connection.execute(
            "SELECT host, value FROM moz_cookies WHERE name = ?", (COOKIE_NAME,)
        ).fetchall()
    return next((value for host, value in rows if _is_roblox_domain(host)), "")


def read_session_cookie(manager, browser: dict, profile_dir: str) -> OperationResult:
    """Return the Roblox session left in a closed browser profile, or "" when there is none."""
    if browser.get("key") == "firefox":
        return OperationResult.success(data=_read_firefox_cookie(profile_dir))

    # Chromium encrypts its cookie file, so the same browser reads it back, without opening a page.
    setup = manager.setup_browser_driver(
        browser=browser, interactive=True, profile_dir=profile_dir, headless=True,
    )
    if not setup:
        return setup
    driver = setup.data
    try:
        cookies = driver.execute_cdp_cmd("Storage.getCookies", {}).get("cookies", [])
        value = next((
            cookie["value"] for cookie in cookies
            if cookie.get("name") == COOKIE_NAME and _is_roblox_domain(cookie.get("domain"))
        ), "")
        return OperationResult.success(data=value)
    finally:
        manager.close_browser_driver(driver)


def sign_in(manager, browser: dict, stop_event: threading.Event | None = None) -> OperationResult:
    """Open the login page, wait until the person closes the browser, then add the account."""
    stop_event = stop_event or threading.Event()
    if not os.path.isfile(str(browser.get("executable_path") or "")):
        return OperationResult.failure(
            "BROWSER_NOT_FOUND", "Browser Not Found",
            "The selected browser could not be found. Choose another one in Settings.",
        )

    profile_dir = manager.create_temp_profile()
    try:
        try:
            process = subprocess.Popen(build_command(browser, profile_dir, SIGN_IN_URL))
        except OSError as exc:
            return OperationResult.failure(
                "BROWSER_START_FAILED", "Browser Could Not Start",
                "The selected browser could not be opened.", detail=str(exc),
            )
        print("[INFO] Sign in to Roblox in the browser, then close its window.")
        while process.poll() is None:
            if stop_event.wait(_POLL_SECONDS):
                _stop_browser(process)
                return OperationResult.failure("SIGN_IN_CANCELLED", "Sign-In Cancelled", "The app is closing.")

        session = read_session_cookie(manager, browser, profile_dir)
        if not session:
            return session
        if not session.data:
            return OperationResult.failure(
                "SIGN_IN_NOT_COMPLETED", "No Account Was Added",
                "The browser was closed before a Roblox account was signed in. "
                "Sign in until the Roblox home page appears, then close the window.",
                retryable=True,
            )
        return _add_account(manager, session.data)
    finally:
        _delete_profile(manager, profile_dir)


def _add_account(manager, cookie: str) -> OperationResult:
    with manager._accounts_lock:
        passwords = {
            name: account["password"] for name, account in manager.accounts.items()
            if isinstance(account, dict) and account.get("password")
        }
    result = manager.import_cookie_account_result(cookie, save=False)
    if not result:
        return result
    username = str(result.data)
    with manager._accounts_lock:
        # The password is never seen here, so signing in again must not erase a saved one.
        if username in passwords:
            manager.accounts[username].setdefault("password", passwords[username])
        manager.save_accounts()
    return result
