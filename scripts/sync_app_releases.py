#!/usr/bin/env python3
"""同步 SakuraMedia 前后端最新正式版到 app-releases.json。

由定时工作流持 GITHUB_TOKEN 调用 GitHub Releases API 生成静态 JSON，
经 GitHub Pages 托管后供客户端一次性拉取，避免客户端直连 api.github.com
触发每 IP 60 次/小时的匿名限流。
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from build_index import ROOT, VERSION_RE, dump_json, github_get

APP_RELEASES_PATH = ROOT / "app-releases.json"
APP_REPOS: dict[str, str] = {
    "frontend": "tinypinglite/sakuramedia",
    "backend": "tinypinglite/sakuramediabe",
}


def fetch_latest_app_release(repo: str, token: str | None) -> dict[str, str | None]:
    """查询指定仓库的最新正式 Release，并做边界结构校验。"""
    release = github_get(
        f"https://api.github.com/repos/{repo}/releases/latest",
        token,
    )
    if not isinstance(release, dict):
        raise ValueError(f"{repo}: latest Release 响应不是 JSON 对象")
    if release.get("draft") or release.get("prerelease"):
        raise ValueError(f"{repo}: latest Release 不是正式版")

    raw_tag = release.get("tag_name")
    tag_name = raw_tag.strip() if isinstance(raw_tag, str) else ""
    if not tag_name.startswith("v") or not VERSION_RE.fullmatch(tag_name[1:]):
        raise ValueError(f"{repo}: tag_name 不是 v<x.y.z> 正式版格式: {raw_tag!r}")

    published_at = release.get("published_at")
    if published_at is not None and not isinstance(published_at, str):
        raise ValueError(f"{repo}: published_at 必须是字符串或 null")

    return {
        "repo": repo,
        "tag_name": tag_name,
        "published_at": published_at,
    }


def build_app_releases_payload(
    channels: dict[str, dict[str, str | None]],
    *,
    previous: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """组装 app-releases.json；版本信息无变化时沿用原 updated_at，避免空提交。"""
    previous_updated_at = None
    if (
        isinstance(previous, dict)
        and previous.get("schema_version") == 1
        and all(previous.get(name) == entry for name, entry in channels.items())
        and isinstance(previous.get("updated_at"), str)
        and previous["updated_at"]
    ):
        previous_updated_at = previous["updated_at"]

    timestamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema_version": 1,
        "updated_at": previous_updated_at or timestamp,
        "frontend": channels["frontend"],
        "backend": channels["backend"],
    }


def _load_previous(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def main() -> int:
    token = os.environ.get("GITHUB_TOKEN") or None
    channels: dict[str, dict[str, str | None]] = {}
    for name, repo in APP_REPOS.items():
        try:
            channels[name] = fetch_latest_app_release(repo, token)
        except (ValueError, urllib.error.URLError, TimeoutError) as error:
            print(f"同步应用版本失败 -> {error}", file=sys.stderr)
            return 1

    payload = build_app_releases_payload(
        channels,
        previous=_load_previous(APP_RELEASES_PATH),
    )
    changed = dump_json(APP_RELEASES_PATH, payload)
    status = "已更新" if changed else "无变化"
    print(
        f"app-releases.json {status}: "
        f"frontend={channels['frontend']['tag_name']} "
        f"backend={channels['backend']['tag_name']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
