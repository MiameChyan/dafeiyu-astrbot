# -*- coding: utf-8 -*-
"""首次私聊通知（纯逻辑，不依赖 AstrBot，便于测试）。

起因（2026-12-07）：白名单改为只管群，私聊不受限制，因为好友都是搭档同意才加上的。
搭档的要求是：有人第一次私聊她时，先在搭档私聊里说一声，再照常回；同一个人以后再私聊
不再通知。QQ 的群临时会话（不是好友，OpenQQ 给的 sub_type 是 "group"）不算好友，直接不理。

记录存在插件数据目录的 dm_seen.json：{"version": 1, "seen": {"号码": 首次通知时间戳}}。
文件坏了就移到 .corrupt-<时间> 再从空记录开始（宁可多通知一次，也不漏）。
"""
from __future__ import annotations

import json
import os
import time

FILE_NAME = "dm_seen.json"


def is_message(raw) -> bool:
    return hasattr(raw, "get") and raw.get("post_type") == "message"


def is_temp_session(raw) -> bool:
    """群临时会话：不是好友，经群发来的私聊。"""
    return (
        is_message(raw)
        and raw.get("message_type") == "private"
        and raw.get("sub_type") == "group"
    )


def partner_ids(admins) -> list[str]:
    """admins_id 里的 QQ 号（去掉 "astrbot" 这类非数字项），保持顺序、去重。"""
    out = []
    for a in admins or []:
        a = str(a).strip()
        if a.isdigit() and a not in out:
            out.append(a)
    return out


def notice_text(name: str, uid: str) -> str:
    name = str(name or "").strip()
    who = f"{name}（{uid}）" if name and name != uid else uid
    return f"{who}第一次来私聊我了"


class SeenStore:
    def __init__(self, path: str | None):
        self.path = path
        self.seen: dict[str, float] = {}
        self._load()

    def _load(self) -> None:
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            seen = data.get("seen") if isinstance(data, dict) else None
            if not isinstance(seen, dict):
                raise ValueError("缺少 seen")
            self.seen = {str(k): float(v) for k, v in seen.items()}
        except Exception:
            try:
                os.replace(self.path, f"{self.path}.corrupt-{int(time.time())}")
            except OSError:
                pass
            self.seen = {}

    def has(self, uid: str) -> bool:
        return str(uid) in self.seen

    def add(self, uid: str, ts: float) -> None:
        self.seen[str(uid)] = float(ts)
        self._save()

    def _save(self) -> None:
        if not self.path:
            return
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "seen": self.seen}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
