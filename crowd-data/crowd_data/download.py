"""Polite file downloader. Keeps every raw file untouched and records it in a manifest."""
from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

import requests

# fetch(url) -> iterable of byte chunks. Injected so tests never touch the network.
Fetcher = Callable[[str], Iterable[bytes]]


def http_fetcher(cfg: dict) -> Fetcher:
    d = cfg["download"]

    def fetch(url: str) -> Iterable[bytes]:
        with requests.get(url, stream=True, timeout=d["timeout_seconds"],
                          headers={"User-Agent": d["user_agent"]}) as r:
            r.raise_for_status()
            yield from r.iter_content(chunk_size=d["chunk_bytes"])

    return fetch


def _manifest_path(raw_root: Path) -> Path:
    return raw_root / "manifest.json"


def load_manifest(raw_root: Path) -> dict:
    p = _manifest_path(raw_root)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def download(url: str, dest: Path, raw_root: Path, fetch: Fetcher, force: bool = False) -> dict:
    """Download url to dest (atomic: .part then rename). Skips files already downloaded unless force.

    Returns the manifest entry: url, path, bytes, sha256, downloaded_at, skipped.
    """
    manifest = load_manifest(raw_root)
    key = str(dest.relative_to(raw_root)).replace("\\", "/")
    if dest.exists() and not force and key in manifest:
        return {**manifest[key], "skipped": True}

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    sha, size = hashlib.sha256(), 0
    with open(part, "wb") as fh:
        for chunk in fetch(url):
            fh.write(chunk)
            sha.update(chunk)
            size += len(chunk)
    if size == 0:
        part.unlink(missing_ok=True)
        raise IOError(f"empty download: {url}")
    part.replace(dest)

    entry = {"url": url, "path": key, "bytes": size, "sha256": sha.hexdigest(),
             "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    manifest[key] = entry
    raw_root.mkdir(parents=True, exist_ok=True)
    _manifest_path(raw_root).write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return {**entry, "skipped": False}


def pause(cfg: dict) -> None:
    time.sleep(cfg["download"]["polite_delay_seconds"])
