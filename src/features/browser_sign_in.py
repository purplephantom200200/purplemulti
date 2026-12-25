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
from typing import Callable

import psutil

from classes.operation_result import OperationResult

SIGN_IN_URL = "https://www.roblox.com/login"
COOKIE_NAME = ".ROBLOSECURITY"
COOKIE_DOMAIN = "roblox.com"
_POLL_SECONDS = 0.5


def build_command(browser: dict, profile_dir: str, url: str, area: tuple[int, int, int, int] | None = None) -> list[str]:
    # area is (x, y, width, height); Firefox has no option for the position.
    executable = str(browser["executable_path"])
    if browser.get("key") == "firefox":
        # Without -wait-for-browser, firefox.exe is a launcher that exits at once.
        size = ["-width", str(area[2]), "-height", str(area[3])] if area else []
        return [executable, "-no-remote", "-wait-for-browser", "-profile", profile_dir, *size, url]
    placement = [f"--window-position={area[0]},{area[1]}", f"--window-size={area[2]},{area[3]}"] if area else []
    return [
        executable,
        f"--user-data-dir={profile_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-mode",  # closing the window must end the process
        *placement,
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


def listed_password(username: str, pairs: list[tuple[str, str]]) -> str:
    """Return the password of the account that was really signed in, "" when it is not known.

    Any window can be used for any account, so only the name tells which one it was. An
    e-mail login cannot be compared with a name: it counts only when it is the only one.
    """
    for login, password in pairs:
        if login.lower() == username.lower():
            return password
    by_email = [password for login, password in pairs if "@" in login]
    return by_email[0] if len(by_email) == 1 else ""


def window_area(slot: int, count: int, screen: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Place window number slot of count side by side, on two rows from four windows."""
    left, top, width, height = screen
    columns = max(1, count if count <= 3 else -(-count // 2))
    rows = -(-count // columns)
    cell_width, cell_height = width // columns, height // rows
    # Roblox needs about 500 x 600: smaller cells overlap, but stay on the screen.
    window_width = min(width, max(500, min(700, cell_width)))
    window_height = min(height, max(600, min(800, cell_height)))
    x = min(left + (slot % columns) * cell_width, left + width - window_width)
    y = min(top + (slot // columns) * cell_height, top + height - window_height)
    return x, y, window_width, window_height


def sign_in(
    manager, browser: dict, stop_event: threading.Event | None = None, *,
    area: tuple[int, int, int, int] | None = None,
    password_for: Callable[[str], str] | None = None,
) -> OperationResult:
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
            process = subprocess.Popen(build_command(browser, profile_dir, SIGN_IN_URL, area))
        except OSError as exc:
            return OperationResult.failure(
                "BROWSER_START_FAILED", "Browser Could Not Start",
                "The selected browser could not be opened.", detail=str(exc),
            )
        print("[INFO] Sign in to Roblox in the browser, then close its window.")
        while process.poll() is None:
            if stop_event.wait(_POLL_SECONDS):
                _stop_browser(process)
                return OperationResult.failure("SIGN_IN_CANCELLED", "Sign-In Cancelled", "The sign-in was stopped.")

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
        return _add_account(manager, session.data, password_for)
    finally:
        _delete_profile(manager, profile_dir)


def _add_account(manager, cookie: str, password_for: Callable[[str], str] | None = None) -> OperationResult:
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
        # What is typed in the browser is never seen here: keep the password from the
        # import list, or the one already saved.
        password = (password_for(username) if password_for else "") or passwords.get(username)
        if password:
            manager.accounts[username]["password"] = password
        manager.save_accounts()
    return result
