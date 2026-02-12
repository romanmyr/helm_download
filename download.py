"""Download HELM Classic benchmark results from Google Cloud Storage.

Fetches the latest (or a specified) release of HELM Classic benchmark data
and saves the core JSON summary files locally.

Usage:
    python download.py                  # Download latest release
    python download.py v0.4.0           # Download a specific release
    python download.py --list-files     # Only list files, don't download
"""

import json
import os
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE_URL = "https://storage.googleapis.com/crfm-helm-public/benchmark_output/"
CONFIG_URL = "https://crfm.stanford.edu/helm/classic/latest/config.js"
DATA_DIR = Path(__file__).parent / "data"

# Core files available at releases/{version}/
RELEASE_FILES = [
    "summary.json",
    "schema.json",
    "run_specs.json",
    "groups.json",
    "groups_metadata.json",
    "runs.json",
    "runs_to_run_suites.json",
]


def fetch_url(url: str, timeout: int = 60) -> bytes:
    """Fetch raw bytes from a URL."""
    req = Request(url, headers={"User-Agent": "helm-download/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_json(url: str, timeout: int = 60):
    """Fetch and parse JSON from a URL."""
    return json.loads(fetch_url(url, timeout=timeout))


def resolve_latest_version() -> str:
    """Discover the latest HELM Classic release version from the frontend config."""
    print(f"Fetching latest version from {CONFIG_URL} ...")
    try:
        raw = fetch_url(CONFIG_URL).decode("utf-8")
    except (HTTPError, URLError) as exc:
        print(f"  Warning: could not fetch config ({exc}), falling back to v0.4.0")
        return "v0.4.0"

    # Parse: window.RELEASE = "v0.4.0";
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("window.RELEASE"):
            # Extract the quoted value
            start = line.index('"') + 1
            end = line.index('"', start)
            version = line[start:end]
            print(f"  Latest version: {version}")
            return version

    print("  Warning: could not parse version from config, falling back to v0.4.0")
    return "v0.4.0"


def download_file(url: str, dest: Path, timeout: int = 120) -> bool:
    """Download a single file. Returns True on success, False on failure."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        start = time.time()
        data = fetch_url(url, timeout=timeout)
        elapsed = time.time() - start
        dest.write_bytes(data)
        size_mb = len(data) / (1024 * 1024)
        print(f"  OK  {dest.name} ({size_mb:.1f} MB, {elapsed:.1f}s)")
        return True
    except HTTPError as exc:
        if exc.code == 404:
            print(f"  SKIP {dest.name} (not found)")
        else:
            print(f"  FAIL {dest.name} (HTTP {exc.code})")
        return False
    except URLError as exc:
        print(f"  FAIL {dest.name} ({exc.reason})")
        return False


def download_release(version: str, list_only: bool = False) -> None:
    """Download all core files for a HELM Classic release."""
    release_url = f"{BASE_URL}releases/{version}/"
    dest_dir = DATA_DIR / version

    print(f"\nRelease: {version}")
    print(f"Source:  {release_url}")
    print(f"Dest:    {dest_dir}\n")

    if list_only:
        print("Files that would be downloaded:")
        for filename in RELEASE_FILES:
            print(f"  {release_url}{filename}")
        return

    dest_dir.mkdir(parents=True, exist_ok=True)

    # Download summary.json first to discover suites
    summary_url = f"{release_url}summary.json"
    summary_dest = dest_dir / "summary.json"
    print("Downloading release files:")
    ok = download_file(summary_url, summary_dest)
    if not ok:
        print(f"\nError: Could not fetch summary.json for release {version}.")
        print("Check that the version exists. Known versions: v0.3.0, v0.4.0")
        sys.exit(1)

    # Parse summary to show release info
    summary = json.loads(summary_dest.read_text(encoding="utf-8"))
    print(f"\n  Release: {summary.get('release', 'unknown')}")
    print(f"  Date:    {summary.get('date', 'unknown')}")
    suites = summary.get("suites", [])
    print(f"  Suites:  {', '.join(suites)}\n")

    # Download remaining release-level files
    succeeded = 1  # already got summary.json
    failed = 0
    for filename in RELEASE_FILES:
        if filename == "summary.json":
            continue
        url = f"{release_url}{filename}"
        dest = dest_dir / filename
        if download_file(url, dest):
            succeeded += 1
        else:
            failed += 1

    # Summary
    print(f"\nDone. {succeeded} files downloaded, {failed} failed/skipped.")
    total_bytes = sum(f.stat().st_size for f in dest_dir.iterdir() if f.is_file())
    total_mb = total_bytes / (1024 * 1024)
    print(f"Total size: {total_mb:.1f} MB in {dest_dir}")


def main():
    args = sys.argv[1:]

    list_only = "--list-files" in args
    if list_only:
        args.remove("--list-files")

    if args and args[0] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)

    version = args[0] if args else None

    if version is None:
        version = resolve_latest_version()

    download_release(version, list_only=list_only)


if __name__ == "__main__":
    main()
