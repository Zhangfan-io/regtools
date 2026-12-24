#!/usr/bin/env python3
"""Sync release assets to a Gitee release via the Gitee OpenAPI v5.

Pure standard library (Python 3.10+), no third-party dependencies. The access
token is never printed; HTTP failures report status + Gitee message only.

Usage::

    python scripts/sync_gitee_release.py \\
        --repo OWNER/REPO --tag TAG --name NAME --token TOKEN \\
        [--body TEXT] [--prerelease] FILE [FILE ...]

The release for ``TAG`` is created if missing (target_commitish ``main``).
Each FILE is uploaded to ``/releases/{id}/attach_files`` with a hand-written
multipart/form-data body (fields ``access_token`` + ``file``). Existing assets
with the same file name are skipped, so re-running is idempotent.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

API_BASE = "https://gitee.com/api/v5"
TIMEOUT_SECONDS = 120
USER_AGENT = "regtools-release-sync/1.0"
_DOWNLOAD_URL_KEYS = ("browser_download_url", "download_url", "html_url", "url")


class ReleaseSyncError(RuntimeError):
    """Expected, user-facing sync failure (token must be redacted before print)."""


def _redact(text: str, token: str) -> str:
    if not token:
        return text
    replacements = {token, urllib.parse.quote(token, safe=""), urllib.parse.quote_plus(token)}
    for secret in sorted(replacements, key=len, reverse=True):
        if secret:
            text = text.replace(secret, "***")
    return text


def _repo_path(repo: str) -> str:
    return urllib.parse.quote(repo.strip("/"), safe="/")


def _api_url(path: str) -> str:
    return f"{API_BASE.rstrip('/')}{path}"


def _error_message(raw: bytes) -> str:
    text = raw.decode("utf-8", "replace").strip()
    if not text:
        return ""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return text
    if isinstance(data, dict):
        for key in ("message", "error_description", "error", "detail"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return json.dumps(data, ensure_ascii=False)
    return text


def _request_json(
    url: str,
    *,
    token: str,
    method: str = "GET",
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> Any:
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", USER_AGENT)
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            body = response.read()
            status = getattr(response, "status", 200)
    except urllib.error.HTTPError as exc:
        try:
            raw = exc.read()
        except Exception:
            raw = b""
        message = _error_message(raw) if raw else str(exc.reason or "")
        message = _redact(
            " ".join(message.split()), token
        )  # single-line, token-safe
        summary = f"Gitee API HTTP {exc.code}"
        if exc.reason:
            summary += f" {exc.reason}"
        raise ReleaseSyncError(
            summary + (f": {message}" if message else "")
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ReleaseSyncError(
            f"Gitee API network error: {_redact(str(reason), token)}"
        ) from None

    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        snippet = _redact(body[:300].decode("utf-8", "replace"), token)
        raise ReleaseSyncError(
            f"Gitee API returned invalid JSON (HTTP {status}): {snippet}"
        ) from None


def _list_releases(repo: str, token: str) -> list[dict[str, Any]]:
    releases: list[dict[str, Any]] = []
    page = 1
    while True:
        params: dict[str, object] = {"access_token": token, "per_page": 100}
        if page > 1:
            params["page"] = page
        url = _api_url(
            f"/repos/{_repo_path(repo)}/releases?{urllib.parse.urlencode(params)}"
        )
        data = _request_json(url, token=token)
        if not isinstance(data, list):
            raise ReleaseSyncError(
                "Gitee API GET releases returned an unexpected response "
                "(expected a JSON list)"
            )
        releases.extend(item for item in data if isinstance(item, dict))
        if len(data) < 100:
            break
        page += 1
    return releases


def _find_release(
    releases: list[dict[str, Any]], tag: str
) -> dict[str, Any] | None:
    for release in releases:
        if release.get("tag_name") == tag:
            return release
    return None


def _asset_names(assets: Any) -> set[str]:
    names: set[str] = set()
    if isinstance(assets, list):
        for asset in assets:
            if isinstance(asset, dict):
                name = asset.get("name")
                if isinstance(name, str) and name:
                    names.add(name)
            elif isinstance(asset, str) and asset:
                names.add(asset)
    return names


def _list_attach_file_names(repo: str, release_id: object, token: str) -> set[str]:
    names: set[str] = set()
    page = 1
    while True:
        params: dict[str, object] = {"access_token": token, "per_page": 100}
        if page > 1:
            params["page"] = page
        url = _api_url(
            f"/repos/{_repo_path(repo)}/releases/{release_id}/attach_files?"
            f"{urllib.parse.urlencode(params)}"
        )
        data = _request_json(url, token=token)
        if not isinstance(data, list):
            raise ReleaseSyncError(
                "Gitee API GET attach_files returned an unexpected response "
                "(expected a JSON list)"
            )
        names |= _asset_names(data)
        if len(data) < 100:
            break
        page += 1
    return names


def _create_release(
    repo: str,
    *,
    tag: str,
    name: str,
    body: str,
    prerelease: bool,
    token: str,
) -> dict[str, Any]:
    payload = {
        "access_token": token,
        "tag_name": tag,
        "name": name,
        "body": body,
        "prerelease": "true" if prerelease else "false",
        "target_commitish": "main",
    }
    data = _request_json(
        _api_url(f"/repos/{_repo_path(repo)}/releases"),
        token=token,
        method="POST",
        data=urllib.parse.urlencode(payload).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if not isinstance(data, dict) or data.get("id") is None:
        raise ReleaseSyncError(
            "Gitee API POST releases succeeded but returned no release id"
        )
    return data


def _multipart_body(token: str, path: Path, boundary: str) -> bytes:
    filename = path.name.replace("\\", "_").replace('"', "%22")
    filename = filename.replace("\r", "").replace("\n", "")
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    chunks: list[bytes] = []

    def add(text: str) -> None:
        chunks.append(text.encode("utf-8"))

    add(f"--{boundary}\r\n")
    add('Content-Disposition: form-data; name="access_token"\r\n\r\n')
    add(token)
    add("\r\n")
    add(f"--{boundary}\r\n")
    add(f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n')
    add(f"Content-Type: {content_type}\r\n\r\n")
    chunks.append(path.read_bytes())
    add("\r\n")
    add(f"--{boundary}--\r\n")
    return b"".join(chunks)


def _upload_asset(
    repo: str, release_id: object, path: Path, token: str
) -> dict[str, Any]:
    boundary = f"----regtools-{secrets.token_hex(16)}"
    body = _multipart_body(token, path, boundary)
    data = _request_json(
        _api_url(f"/repos/{_repo_path(repo)}/releases/{release_id}/attach_files"),
        token=token,
        method="POST",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    if data is not None and not isinstance(data, dict):
        raise ReleaseSyncError(
            f"Gitee API attach_files returned an unexpected response for {path.name}"
        )
    return data or {}


def _download_url(asset: dict[str, Any], repo: str, release_id: object, tag: str) -> str:
    for key in _DOWNLOAD_URL_KEYS:
        value = asset.get(key)
        if isinstance(value, str) and value:
            return value
    asset_id = asset.get("id")
    if asset_id is not None:
        return _api_url(
            f"/repos/{_repo_path(repo)}/releases/{release_id}/attach_files/{asset_id}/download"
        )
    return f"https://gitee.com/{_repo_path(repo)}/releases/tag/{urllib.parse.quote(tag, safe='')}"


def sync_release_assets(
    *,
    repo: str,
    tag: str,
    name: str,
    token: str,
    files: list[str],
    body: str = "",
    prerelease: bool = False,
) -> int:
    """Create/find the Gitee release for *tag* and upload missing assets."""
    if not repo.strip():
        raise ReleaseSyncError("--repo must not be empty (OWNER/REPO)")
    if not tag.strip():
        raise ReleaseSyncError("--tag must not be empty")
    if not name.strip():
        raise ReleaseSyncError("--name must not be empty")
    if not token:
        raise ReleaseSyncError("--token must not be empty")

    paths = [Path(item) for item in files]
    if not paths:
        raise ReleaseSyncError("at least one FILE is required")
    seen: set[str] = set()
    for path in paths:
        if not path.is_file():
            raise ReleaseSyncError(f"file not found: {path}")
        if path.name in seen:
            raise ReleaseSyncError(f"duplicate asset file name in arguments: {path.name}")
        seen.add(path.name)

    releases = _list_releases(repo, token)
    release = _find_release(releases, tag)
    created = False
    if release is None:
        release = _create_release(
            repo, tag=tag, name=name, body=body, prerelease=prerelease, token=token
        )
        created = True
        print(f"Created Gitee release {tag} (id {release.get('id')})", flush=True)
    else:
        print(f"Found existing Gitee release {tag} (id {release.get('id')})", flush=True)

    release_id = release.get("id")
    if release_id is None:
        raise ReleaseSyncError("Gitee release has no id")

    if created:
        existing: set[str] = set()
    elif isinstance(release.get("assets"), list) and release.get("assets"):
        existing = _asset_names(release.get("assets"))
    else:
        # Some release list responses omit/empty assets; verify via attach_files.
        existing = _list_attach_file_names(repo, release_id, token)

    uploaded = 0
    skipped = 0
    for path in paths:
        if path.name in existing:
            print(
                f"Skip {path.name}: asset already exists on Gitee release {tag}",
                flush=True,
            )
            skipped += 1
            continue
        asset = _upload_asset(repo, release_id, path, token)
        asset_name = asset.get("name")
        if not isinstance(asset_name, str) or not asset_name:
            asset_name = path.name
        asset_size = asset.get("size")
        if not isinstance(asset_size, int) or isinstance(asset_size, bool):
            asset_size = path.stat().st_size
        url = _download_url(asset, repo, release_id, tag)
        print(
            f"Uploaded {asset_name} ({asset_size} bytes): {url}",
            flush=True,
        )
        existing.add(path.name)
        existing.add(asset_name)
        uploaded += 1

    print(
        f"Gitee release {tag} asset sync complete: "
        f"{uploaded} uploaded, {skipped} skipped",
        flush=True,
    )
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sync_gitee_release.py",
        description=(
            "Create/find a Gitee release by tag and upload release assets "
            "idempotently via the Gitee OpenAPI v5."
        ),
    )
    parser.add_argument("--repo", required=True, help="Gitee repository OWNER/REPO")
    parser.add_argument("--tag", required=True, help="Release tag name (e.g. v1.2.0)")
    parser.add_argument("--name", required=True, help="Release display name")
    parser.add_argument("--token", required=True, help="Gitee access token")
    parser.add_argument("--body", default="", help="Release description/body")
    parser.add_argument(
        "--prerelease",
        action="store_true",
        help="Mark a newly created release as prerelease (default: false)",
    )
    parser.add_argument(
        "files",
        nargs="+",
        metavar="FILE",
        help="Files to upload as release assets (e.g. dist/*)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        return sync_release_assets(
            repo=args.repo,
            tag=args.tag,
            name=args.name,
            token=args.token,
            files=args.files,
            body=args.body,
            prerelease=args.prerelease,
        )
    except ReleaseSyncError as exc:
        print(f"ERROR: {_redact(str(exc), args.token)}", file=sys.stderr)
        return 1
    except Exception as exc:  # keep token out of unexpected error output
        message = f"{type(exc).__name__}: {exc}"
        print(f"ERROR: {_redact(message, args.token)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
