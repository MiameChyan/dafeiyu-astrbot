# -*- coding: utf-8 -*-
"""斜杠误唤醒（纯逻辑，不依赖 AstrBot，便于测试）。

起因：AstrBot 的唤醒前缀里有“/”（搭档要用 /授权、/心跳、/lmem 这些指令），于是群友发给
别的机器人的 /今日运势、/今日猪猪 也会叫醒她；没对上她的任何指令，就整句交给模型，
她会去抢着回（11-29 她替幽幽子投了 jrrp，被群友说“魔了”）。

判断：群聊消息原文以“/”开头，没有 @ 她、没有引用她、没提她的名字，而且没有命中任何
插件的指令（CommandFilter / CommandGroupFilter / RegexFilter）——就是发给别人的指令，
不该叫醒她。
"""
from __future__ import annotations

COMMAND_FILTERS = {"CommandFilter", "CommandGroupFilter", "RegexFilter"}


def first_text(components) -> str:
    """消息链里第一段非空文字（跳过 @、引用等非文字组件）。"""
    for c in components or []:
        if type(c).__name__ == "Plain":
            t = str(getattr(c, "text", "") or "").strip()
            if t:
                return t
    return ""


def has_command_handler(handlers) -> bool:
    for h in handlers or []:
        for f in getattr(h, "event_filters", None) or []:
            if type(f).__name__ in COMMAND_FILTERS:
                return True
    return False


def slash_meant_for_others(text: str, addressed_me: bool, handlers, names=()) -> bool:
    t = str(text or "").lstrip()
    if not t.startswith("/"):
        return False
    if addressed_me:
        return False
    if any(n and n in t for n in names):
        return False
    return not has_command_handler(handlers)
