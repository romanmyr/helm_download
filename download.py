"""Download HELM Classic benchmark results from Google Cloud Storage.

Fetches the latest (or a specified) release of HELM Classic benchmark data
and saves the core JSON summary files locally. Optionally extracts data for
a single model into smaller per-model files.

Usage:
    python download.py                  # Download latest release
    python download.py v0.4.0           # Download a specific release
    python download.py --list-files     # Only list files, don't download
    python download.py v0.4.0 --list-models
                                        # List all model names in the release
    python download.py v0.4.0 --model openai/text-davinci-003
                                        # Download and extract one model's data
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

    # Check if all release files already exist locally
    existing = [f for f in RELEASE_FILES if (dest_dir / f).exists()]
    if len(existing) == len(RELEASE_FILES):
        total_bytes = sum(
            (dest_dir / f).stat().st_size for f in RELEASE_FILES
        )
        total_mb = total_bytes / (1024 * 1024)
        print(f"All {len(RELEASE_FILES)} files already exist ({total_mb:.1f} MB). Skipping download.")
        return

    # Download summary.json first to discover suites
    summary_url = f"{release_url}summary.json"
    summary_dest = dest_dir / "summary.json"
    print("Downloading release files:")

    if summary_dest.exists():
        print(f"  CACHED {summary_dest.name}")
    else:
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

    # Download remaining release-level files (skip those already on disk)
    succeeded = 1  # already got summary.json
    skipped = 0
    failed = 0
    for filename in RELEASE_FILES:
        if filename == "summary.json":
            continue
        dest = dest_dir / filename
        if dest.exists():
            size_mb = dest.stat().st_size / (1024 * 1024)
            print(f"  CACHED {dest.name} ({size_mb:.1f} MB)")
            succeeded += 1
            skipped += 1
            continue
        url = f"{release_url}{filename}"
        if download_file(url, dest):
            succeeded += 1
        else:
            failed += 1

    # Summary
    downloaded = succeeded - 1 - skipped  # subtract summary.json and cached
    print(f"\nDone. {downloaded} downloaded, {skipped} cached, {failed} failed.")
    total_bytes = sum(f.stat().st_size for f in dest_dir.iterdir() if f.is_file())
    total_mb = total_bytes / (1024 * 1024)
    print(f"Total size: {total_mb:.1f} MB in {dest_dir}")


def sanitize_model_name(model: str) -> str:
    """Convert model name to a filesystem-safe string (e.g. 'openai/text-davinci-003' -> 'openai_text-davinci-003')."""
    return model.replace("/", "_")


def list_models(version: str) -> None:
    """Print all unique model names found in the downloaded run_specs.json."""
    dest_dir = DATA_DIR / version
    run_specs_path = dest_dir / "run_specs.json"

    if not run_specs_path.exists():
        print(f"Error: {run_specs_path} not found. Download the release first:")
        print(f"  python download.py {version}")
        sys.exit(1)

    print(f"Reading models from {run_specs_path} ...")
    data = json.loads(run_specs_path.read_text(encoding="utf-8"))

    models = sorted({
        entry["adapter_spec"]["model"]
        for entry in data
        if "adapter_spec" in entry and "model" in entry["adapter_spec"]
    })

    print(f"\n{len(models)} models found in {version}:\n")
    for model in models:
        print(f"  {model}")


def extract_model_data(version: str, model: str) -> None:
    """Extract data for a single model from downloaded JSON files into smaller per-model files."""
    dest_dir = DATA_DIR / version
    safe_name = sanitize_model_name(model)

    print(f"\nExtracting data for model: {model}")
    print(f"  Filename suffix: {safe_name}\n")

    # --- runs.json: filter by [].run_spec.adapter_spec.model ---
    runs_path = dest_dir / "runs.json"
    if runs_path.exists():
        print(f"  Processing runs.json ...")
        start = time.time()
        data = json.loads(runs_path.read_text(encoding="utf-8"))
        filtered = [
            entry for entry in data
            if (entry.get("run_spec", {})
                     .get("adapter_spec", {})
                     .get("model") == model)
        ]
        out_path = dest_dir / f"runs_{safe_name}.json"
        out_path.write_text(json.dumps(filtered, indent=2), encoding="utf-8")
        elapsed = time.time() - start
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"    -> {out_path.name}: {len(filtered)} runs ({size_mb:.1f} MB, {elapsed:.1f}s)")
    else:
        print(f"  SKIP runs.json (not found)")

    # --- run_specs.json: filter by [].adapter_spec.model ---
    run_specs_path = dest_dir / "run_specs.json"
    if run_specs_path.exists():
        print(f"  Processing run_specs.json ...")
        start = time.time()
        data = json.loads(run_specs_path.read_text(encoding="utf-8"))
        filtered = [
            entry for entry in data
            if entry.get("adapter_spec", {}).get("model") == model
        ]
        out_path = dest_dir / f"run_specs_{safe_name}.json"
        out_path.write_text(json.dumps(filtered, indent=2), encoding="utf-8")
        elapsed = time.time() - start
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"    -> {out_path.name}: {len(filtered)} specs ({size_mb:.1f} MB, {elapsed:.1f}s)")
    else:
        print(f"  SKIP run_specs.json (not found)")

    # --- runs_to_run_suites.json: filter keys containing model=<underscore_name> ---
    suites_path = dest_dir / "runs_to_run_suites.json"
    if suites_path.exists():
        print(f"  Processing runs_to_run_suites.json ...")
        start = time.time()
        data = json.loads(suites_path.read_text(encoding="utf-8"))
        model_key = f"model={safe_name}"
        filtered = {
            key: value for key, value in data.items()
            if model_key in key
        }
        out_path = dest_dir / f"runs_to_run_suites_{safe_name}.json"
        out_path.write_text(json.dumps(filtered, indent=2), encoding="utf-8")
        elapsed = time.time() - start
        size_mb = out_path.stat().st_size / (1024 * 1024)
        print(f"    -> {out_path.name}: {len(filtered)} entries ({size_mb:.1f} MB, {elapsed:.1f}s)")
    else:
        print(f"  SKIP runs_to_run_suites.json (not found)")

    print(f"\nModel extraction complete.")


def main():
    args = sys.argv[1:]

    list_only = "--list-files" in args
    if list_only:
        args.remove("--list-files")

    list_models_flag = "--list-models" in args
    if list_models_flag:
        args.remove("--list-models")

    model_name = None
    if "--model" in args:
        idx = args.index("--model")
        if idx + 1 >= len(args):
            print("Error: --model requires a model name argument.")
            print("Example: python download.py v0.4.0 --model openai/text-davinci-003")
            sys.exit(1)
        model_name = args[idx + 1]
        del args[idx:idx + 2]

    if args and args[0] in ("-h", "--help"):
        print(__doc__.strip())
        sys.exit(0)

    # Remaining positional arg is the version
    version = args[0] if args else None

    if version is None:
        version = resolve_latest_version()

    if list_models_flag:
        list_models(version)
        return

    download_release(version, list_only=list_only)

    if model_name and not list_only:
        extract_model_data(version, model_name)


if __name__ == "__main__":
    main()
