"""Update check against GitHub releases for VS Edit Builder.

The GitHub repository address is kept in REPO_URL only. The GitHub API request
uses no token and sends no user data.
"""

from __future__ import annotations

import json
import re
import urllib.request

from version import APP_VERSION

# The one place that holds the GitHub repository address.
REPO_URL = "https://github.com/epikpencil/VsEditBuilder"

_REPO_PATH = REPO_URL.split("github.com/", 1)[-1].strip("/")
LATEST_RELEASE_API_URL = "https://api.github.com/repos/%s/releases/latest" % _REPO_PATH
RELEASES_PAGE_URL = REPO_URL + "/releases/latest"

REQUEST_TIMEOUT_SECONDS = 6


class UpdateInfo:
    """One newer GitHub release."""

    def __init__(self, version, notes="", page_url=""):
        self.version = str(version or "").strip()
        self.notes = str(notes or "")
        self.page_url = str(page_url or "") or RELEASES_PAGE_URL


def version_key(text):
    """Turn version text like "v1.22.0" into a number tuple. None if no numbers."""
    match = re.match(r"^\s*[vV]?(\d+(?:\.\d+)*)", str(text or ""))
    if not match:
        return None
    numbers = [int(part) for part in match.group(1).split(".")]
    while len(numbers) < 4:
        numbers.append(0)
    return tuple(numbers[:4])


def is_newer(latest_text, current_text):
    """True when latest_text is higher than current_text. Compares numbers, not text."""
    latest = version_key(latest_text)
    current = version_key(current_text)
    if latest is None or current is None:
        return False
    return latest > current


def fetch_latest_release(timeout=REQUEST_TIMEOUT_SECONDS):
    """Read the latest published GitHub release. Raises on any error."""
    request = urllib.request.Request(
        LATEST_RELEASE_API_URL,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "VSEditBuilder/" + APP_VERSION,
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8", errors="replace"))
    if not isinstance(data, dict):
        return None
    tag = str(data.get("tag_name") or "").strip()
    if not tag or version_key(tag) is None:
        return None
    return UpdateInfo(
        version=tag,
        notes=str(data.get("body") or ""),
        page_url=str(data.get("html_url") or RELEASES_PAGE_URL),
    )


def check_for_update(current_version=APP_VERSION, fetch=None):
    """Return UpdateInfo when a newer release exists, else None. Raises on errors."""
    if fetch is None:
        fetch = fetch_latest_release
    info = fetch()
    if info is None:
        return None
    if not is_newer(info.version, current_version):
        return None
    return info
