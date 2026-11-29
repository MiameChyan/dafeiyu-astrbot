# -*- coding: utf-8 -*-
"""群聊里的机器人冷却（纯逻辑，不依赖 AstrBot，便于测试）。

起因：别的机器人一直 @ 她，她每条都回，两只机器人在群里对聊刷屏，真人插不上话。

- 识别：每个群里每个人各算一个分数，>= SCORE_THRESHOLD 就当机器人。
  - 昵称 / 群名片带关键词（bot、机器人、骰娘……）：直接算机器人；
  - BURST_WINDOW 秒内 @ 她或回复她 >= BURST_COUNT 次：+2（每个窗口最多加一次）；
  - 她刚说完话，对方就发来一条打字速度不可能打完的消息（每秒 > FAST_CPS 字）：+1。
  分数只算 flag_ttl 之内的，没有新的可疑行为就自然解除。搭档和“一定不是”名单永远不算；
  “一定是”名单永远算。
- 冷却：她回了机器人一次以后，同一个群 cooldown 秒内不马上接机器人的话，而是像人一样
  先攒着：冷却期间第一条机器人消息领头等待，后面的交给它；冷却一到，领头消息带着这段
  时间里机器人说的全部内容只回一次。“回了”以消息真正发出去为准。
- max_turns > 0 时，连着接了这么多轮要等真人说话才重新计数；0 表示不限，只靠冷却控频率。
- 领头消息万一在等待中被别的插件停掉，攒下的话不丢：在这个群下一条放行的消息后面补一行说明。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

SCORE_THRESHOLD = 3
BURST_COUNT = 3
BURST_WINDOW = 60.0
BURST_POINTS = 1  # 保守：要三轮连续 @（或加上抢答）才认定
FAST_CPS = 8.0
FAST_WINDOW = 20.0
FAST_POINTS = 1
NOTE_MAX_SNIPPETS = 3
SNIPPET_CHARS = 30


@dataclass
class GuardSettings:
    enable: bool = True
    cooldown_seconds: float = 30.0
    max_turns: int = 0  # 0 = 不限
    tick_seconds: float = 0.5
    flag_ttl_seconds: float = 1800.0
    note_ttl_seconds: float = 600.0
    name_keywords: list = field(default_factory=lambda: ["bot", "机器人", "骰娘", "AI"])
    always_ids: list = field(default_factory=list)
    never_ids: list = field(default_factory=list)

    @classmethod
    def from_config(cls, cfg) -> "GuardSettings":
        cfg = cfg if hasattr(cfg, "get") else {}
        d = cls()

        def num(key, default, lo, hi):
            try:
                v = float(cfg.get(key, default))
            except (TypeError, ValueError):
                return default
            if v != v:  # NaN
                return default
            return min(hi, max(lo, v))

        def str_list(key, default):
            v = cfg.get(key, default)
            if not isinstance(v, list):
                return list(default)
            return [str(x).strip() for x in v if str(x).strip()]

        return cls(
            enable=bool(cfg.get("bot_guard_enable", True)),
            cooldown_seconds=num("bot_cooldown_seconds", d.cooldown_seconds, 0.0, 3600.0),
            max_turns=int(num("bot_max_turns", d.max_turns, 0, 50)),
            flag_ttl_seconds=num("bot_flag_ttl_seconds", d.flag_ttl_seconds, 60.0, 86400.0),
            note_ttl_seconds=num("bot_note_ttl_seconds", d.note_ttl_seconds, 0.0, 86400.0),
            name_keywords=str_list("bot_name_keywords", d.name_keywords),
            always_ids=str_list("bot_always_ids", []),
            never_ids=str_list("bot_never_ids", []),
        )


def name_matches(names, keywords) -> bool:
    """昵称 / 群名片里有没有关键词。两个字母以内的英文词（如 AI）要独立成词，免得误伤 Kai、Mai。"""
    for name in names or []:
        n = str(name or "")
        if not n:
            continue
        for kw in keywords or []:
            kw = str(kw or "").strip()
            if not kw:
                continue
            if kw.isascii() and kw.isalpha() and len(kw) <= 2:
                if re.search(rf"(?<![A-Za-z]){re.escape(kw)}(?![A-Za-z])", n, re.IGNORECASE):
                    return True
            elif kw.lower() in n.lower():
                return True
    return False


@dataclass
class Gathered:
    name: str
    text: str
    components: list
    at: float


def merge_gathered(entries, self_id: str, is_self_at, make_plain) -> tuple[str, list]:
    """把攒下的几条合成一条：文字逐行拼（不止一个人说时每行前面带名字）。
    消息链重建为：最前面一个 @ 她（保证合并后仍是一条 @ 她的消息）+ 第一个引用 +
    图片等其他组件 + 一段合并后的文字（group_chat_plus 从消息链取文字，要和 message_str 一致）。"""
    speakers = {e.name for e in entries}
    many = len(speakers) > 1
    lines = []
    for e in entries:
        t = str(e.text or "").strip()
        if t:
            lines.append(f"{e.name}：{t}" if many else t)
    text = "\n".join(lines)
    head: list = []
    others: list = []
    has_at = has_reply = False
    for e in entries:
        for c in e.components or []:
            kind = type(c).__name__
            if is_self_at(c, self_id):
                if not has_at:
                    head.insert(0, c)
                    has_at = True
            elif kind == "Reply":
                if not has_reply:
                    head.append(c)
                    has_reply = True
            elif kind != "Plain":
                others.append(c)
    comps = head + others
    if text:
        comps.append(make_plain(text))
    return text, comps


def snippet(text: str) -> str:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = t.replace("[", "【").replace("]", "】")
    if len(t) > SNIPPET_CHARS:
        t = t[:SNIPPET_CHARS] + "…"
    return t


class BotGuard:
    """单线程 asyncio 下使用，无需加锁。键都是 (群号, QQ 号) 的字符串。"""

    def __init__(self, settings: GuardSettings) -> None:
        self.s = settings
        self.signals: dict[tuple, list] = {}       # (g, uid) -> [(t, 分数)]
        self.addressed: dict[tuple, list] = {}     # (g, uid) -> [t]，@ 她 / 回复她的时间
        self.burst_awarded: dict[tuple, float] = {}
        self.last_sent: dict[str, float] = {}      # 她在这个群最近一次发出消息
        self.last_bot_reply: dict[str, float] = {}
        self.turns: dict[str, int] = {}
        self.held: dict[str, list] = {}            # g -> [(t, 名字, 片段)]
        self.pending: dict[str, tuple] = {}        # g -> (领头 event, [Gathered])

    # ---------------------------------------------------------------- 识别
    def observe(self, g, uid, text: str, addressed_me: bool, now: float, exempt: bool = False) -> None:
        key = (str(g), str(uid))
        if exempt:
            return
        self._prune(key, now)
        if addressed_me:
            times = [t for t in self.addressed.get(key, []) if now - t <= BURST_WINDOW]
            times.append(now)
            self.addressed[key] = times
            last = self.burst_awarded.get(key)
            if len(times) >= BURST_COUNT and (last is None or now - last > BURST_WINDOW):
                self.signals.setdefault(key, []).append((now, BURST_POINTS))
                self.burst_awarded[key] = now
        sent = self.last_sent.get(str(g))
        chars = len(re.sub(r"\s", "", str(text or "")))
        if sent is not None and chars:
            dt = now - sent
            if 0 <= dt <= FAST_WINDOW and chars / max(dt, 0.5) > FAST_CPS:
                self.signals.setdefault(key, []).append((now, FAST_POINTS))

    def score(self, g, uid, now: float) -> int:
        key = (str(g), str(uid))
        self._prune(key, now)
        return sum(p for _, p in self.signals.get(key, []))

    def is_bot(self, g, uid, names, now: float, exempt: bool = False) -> bool:
        uid = str(uid)
        if uid in self.s.always_ids:
            return True
        if exempt or uid in self.s.never_ids:
            return False
        if name_matches(names, self.s.name_keywords):
            return True
        return self.score(g, uid, now) >= SCORE_THRESHOLD

    def _prune(self, key, now: float) -> None:
        sig = self.signals.get(key)
        if sig:
            kept = [(t, p) for t, p in sig if now - t <= self.s.flag_ttl_seconds]
            if kept:
                self.signals[key] = kept
            else:
                del self.signals[key]

    # ---------------------------------------------------------------- 冷却
    def turns_exhausted(self, g) -> bool:
        return self.s.max_turns > 0 and self.turns.get(str(g), 0) >= self.s.max_turns

    def release_at(self, g):
        """冷却结束的时刻；没在冷却返回 None。"""
        last = self.last_bot_reply.get(str(g))
        return None if last is None else last + self.s.cooldown_seconds

    def should_hold(self, g, now: float) -> bool:
        if self.turns_exhausted(g):
            return True
        at = self.release_at(g)
        return at is not None and now < at

    # ---------------------------------------------------------------- 攒着一起回
    def gather(self, g, leader, entry, is_alive=None) -> bool:
        """冷却中的机器人消息加入本群这一批；返回 True 表示它领头（负责等待和回复）。"""
        g = str(g)
        batch = self.pending.get(g)
        if batch is not None and (is_alive is None or is_alive(batch[0])):
            batch[1].append(entry)
            return False
        if batch is not None:  # 旧领头已经死了：它攒的话别丢，转成说明
            for e in batch[1]:
                self.hold(g, e.name, e.text, e.at)
        self.pending[g] = (leader, [entry])
        return True

    def take_pending(self, g):
        return self.pending.pop(str(g), None)

    def drop_pending(self, g, leader) -> None:
        """领头在等待中被停掉：攒下的话转成说明，下一条放行的消息带上。"""
        g = str(g)
        batch = self.pending.get(g)
        if batch is not None and batch[0] is leader:
            del self.pending[g]
            for e in batch[1]:
                self.hold(g, e.name, e.text, e.at)

    def on_human(self, g) -> None:
        self.turns.pop(str(g), None)

    def on_sent(self, g, now: float, to_bot: bool) -> None:
        g = str(g)
        self.last_sent[g] = now
        if to_bot:
            self.last_bot_reply[g] = now
            self.turns[g] = self.turns.get(g, 0) + 1

    # ---------------------------------------------------------------- 拦下的话
    def hold(self, g, name: str, text: str, now: float) -> None:
        self.held.setdefault(str(g), []).append((now, str(name or "").strip() or "有人", snippet(text)))

    def pop_note(self, g, now: float) -> str:
        items = [x for x in self.held.pop(str(g), []) if now - x[0] <= self.s.note_ttl_seconds]
        if not items:
            return ""
        speakers = []
        for _, name, _ in items:
            if name not in speakers:
                speakers.append(name)
        many = len(speakers) > 1
        shown = [x for x in items if x[2]][-NOTE_MAX_SNIPPETS:]
        parts = [f"{name}“{text}”" if many else f"“{text}”" for _, name, text in shown]
        head = f"[刚才 {'、'.join(speakers)} 又说了 {len(items)} 句，你没接"
        return head + ("：" + "".join(parts) if parts else "") + "]"
