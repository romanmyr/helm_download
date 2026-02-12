# HELM Classic Benchmark Downloader

Download [HELM Classic](https://crfm.stanford.edu/helm/classic/latest/) benchmark results from Stanford CRFM's public Google Cloud Storage bucket.

## Requirements

Python 3.7+ (stdlib only, no dependencies).

## Usage

```bash
# Download the latest release
python download.py

# Download a specific release
python download.py v0.4.0

# Preview files without downloading
python download.py --list-files
```

## Downloaded Files

Files are saved to `data/{version}/`:

| File | Description | Typical Size |
|------|-------------|-------------|
| `summary.json` | Release metadata and suite list | <1 KB |
| `schema.json` | Models, metrics, perturbations | ~200 KB |
| `run_specs.json` | All run specifications | ~26 MB |
| `groups.json` | Aggregated group tables | ~78 KB |
| `groups_metadata.json` | Group descriptions and taxonomy | ~42 KB |
| `runs.json` | All runs with full statistics | ~1.5 GB |
| `runs_to_run_suites.json` | Run-to-suite mapping | ~900 KB |

## How It Works

1. Fetches the HELM Classic [frontend config](https://crfm.stanford.edu/helm/classic/latest/config.js) to resolve the latest version
2. Downloads the 7 core JSON files from `releases/{version}/` on GCS
3. Saves everything to `data/{version}/` locally

Data source: `https://storage.googleapis.com/crfm-helm-public/benchmark_output/`
