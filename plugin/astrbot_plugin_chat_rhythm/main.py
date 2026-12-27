# -*- coding: utf-8 -*-
"""私聊连发合并 + 纯表情包按概率不回，让回复节奏更像真人。

- 对方连着发几条时，第一条领头等待：最后一条之后静默够久、且对方不在打字（NapCat
  “输入状态”通知），才带着全部文字和图片只回一次；一直在打字也最多等 max_wait 秒。
- 这一批全是表情包（不含普通照片）时，按 sticker_skip_probability 直接不回；对方下一条
  消息前会加一行说明，让她知道看到了但没回。
- 指令（/、.、。开头）和群聊不受影响；插件自身出错时一律放行原消息。
优先级低于 face_convert（它先把表情、图片翻译成文字），所以合并的是翻译后的文本。

群聊机器人冷却（bot_guard.py）：别的机器人一直找她时，回过一次就冷却一阵；冷却中机器人
说的话先攒着，冷却一到合成一条让她回一次。在 face_convert 和 group_chat_plus 之前执行
（优先级 1），攒着的消息不会各自触发回复；出错时把攒下的并进来放行，不丢消息。

斜杠误唤醒（wake_guard.py）：群里发给别的机器人的 /指令（没命中她的指令、没叫她）只撤掉唤醒标记，
不交给模型；消息本身不拦。

首次私聊通知（dm_notice.py）：白名单只管群、私聊放行之后，有人第一次私聊她时，先在搭档私聊里
说一声再照常回；群临时会话（不是好友）直接不理。通知没发出去就不记，下次再试。
"""
import asyncio
import os
import random
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

try:
    from . import rhythm as R
    from . import bot_guard as BG
    from . import wake_guard as WG
    from . import dm_notice as DN
except ImportError:  # 测试里按文件加载
    import rhythm as R
    import bot_guard as BG
    import wake_guard as WG
    import dm_notice as DN

SELF_NAMES = ("大肥鱼", "伽拉忒亚", "Galatea", "galatea")
PLUGIN_NAME = "astrbot_plugin_chat_rhythm"


@register(
    "astrbot_plugin_chat_rhythm",
    "dafeiyu-tools",
    "私聊连发合并、纯表情包按概率不回、群聊机器人冷却，让回复节奏更像真人",
    "1.3.0",
)
class ChatRhythmPlugin(Star):
    def __init__(self, context: Context, config: dict | None = None):
        super().__init__(context)
        self.settings = R.Settings.from_config(config)
        self.state = R.RhythmState()
        self.guard = BG.BotGuard(BG.GuardSettings.from_config(config))
        cfg = config if hasattr(config, "get") else {}
        self.wake_guard_enable = bool(cfg.get("wake_guard_enable", True))
        self.dm_notify_enable = bool(cfg.get("dm_notify_enable", True))
        self.block_temp_session = bool(cfg.get("block_temp_session", True))
        self._dm_store = None  # 第一次用到时再读文件
        self._dm_inflight: set[str] = set()
        self._now = time.time
        self._clock = time.monotonic
        self._sleep = asyncio.sleep
        self._random = random.random

    @filter.event_message_type(filter.EventMessageType.ALL, priority=-10)
    async def on_message(self, event: AstrMessageEvent):
        try:
            await self._handle(event)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"[chat_rhythm] 处理出错，放行原消息：{type(e).__name__}: {e}")
            self._release(event)

    async def _handle(self, event) -> None:
        raw = getattr(event.message_obj, "raw_message", None)
        key = event.unified_msg_origin
        typing = R.parse_typing(raw)
        if typing is not None:
            self.state.on_typing(key, typing, self._clock())
            return
        s = self.settings
        if not s.enable or not event.is_private_chat():
            return
        if not hasattr(raw, "get") or raw.get("post_type") != "message":
            return
        if raw.get("reach_out_thought"):
            return  # reach_out 构造的念头：单独处理，不和对方的连发拼在一起
        text = (event.message_str or "").strip()
        comps = list(getattr(event.message_obj, "message", None) or [])
        if not text and not comps:
            return
        if R.is_command(text, s.command_prefixes):
            return

        entry = R.Entry(text=text, components=comps, sticker_only=R.is_sticker_only(raw.get("message")))
        leads = self.state.add_message(key, event, entry, self._clock(),
                                       is_alive=lambda ev: not ev.is_stopped())
        if not leads:
            event.stop_event()  # 内容已交给领头消息
            return

        while not self.state.wait_done(key, self._clock(), s):
            if event.is_stopped():
                self.state.discard(key, event)
                logger.info("[chat_rhythm] 等待中被打断，这一批不再回复")
                return
            await self._sleep(s.tick_seconds)
        if event.is_stopped():
            self.state.discard(key, event)
            return

        burst = self.state.take(key)
        if burst is None or burst.leader != event:
            return
        self._absorb(event, burst)
        now = self._clock()
        if R.should_skip(burst.entries, s.sticker_skip_probability, self._random()):
            self.state.remember_skipped(key, len(burst.entries), now)
            event.stop_event()
            logger.info(f"[chat_rhythm] 只有表情包（{len(burst.entries)} 条），这次不回")
            return
        note = R.skipped_note(self.state.pop_skipped(key, now, s.skipped_note_ttl_seconds))
        if note:
            # 只加一行说明，不把旧图再交给模型：她知道自己看到了没回，但不会回头评论那张图
            event.message_str = note + "\n" + event.message_str
            logger.info(f"[chat_rhythm] 带上没回的表情包说明：{note}")
            if hasattr(event.message_obj, "message_str"):
                event.message_obj.message_str = event.message_str

    # ---------------------------------------------------------------- 首次私聊通知
    # 优先级 2：在 face_convert（0）和私聊合并（-10）之前，先通知搭档，她再回。
    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE, priority=2)
    async def on_private_message(self, event: AstrMessageEvent):
        try:
            await self._first_dm(event)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"[chat_rhythm] 首次私聊通知出错，放行原消息：{type(e).__name__}: {e}")

    async def _first_dm(self, event) -> None:
        raw = getattr(event.message_obj, "raw_message", None)
        if not DN.is_message(raw) or raw.get("reach_out_thought"):
            return  # 输入状态等通知、她自己的念头都不算有人来私聊
        uid = str(event.get_sender_id() or "")
        if not uid or uid == str(event.get_self_id()):
            return
        admins = self._admins()
        if uid in admins:
            return
        if self.block_temp_session and DN.is_temp_session(raw):
            event.stop_event()
            logger.info(f"[chat_rhythm] {uid} 是群临时会话，不是好友，不回")
            return
        if not self.dm_notify_enable:
            return
        store = self._dm_seen()
        if store.has(uid) or uid in self._dm_inflight:
            return
        partners = DN.partner_ids(sorted(admins))
        if not partners:
            logger.warning("[chat_rhythm] admins_id 里没有 QQ 号，首次私聊没法通知搭档")
            return
        self._dm_inflight.add(uid)
        try:
            text = DN.notice_text(event.get_sender_name(), uid)
            platform = str(event.unified_msg_origin).split(":", 1)[0]
            sent = False
            for p in partners:
                sent = await self._send_private(platform, p, text) or sent
            if sent:
                store.add(uid, self._now())
                logger.info(f"[chat_rhythm] {uid} 第一次私聊，已通知搭档")
            else:
                logger.warning(f"[chat_rhythm] {uid} 第一次私聊，通知搭档没发出去，下次再试")
        finally:
            self._dm_inflight.discard(uid)

    async def _send_private(self, platform: str, uid: str, text: str) -> bool:
        try:
            from astrbot.api.event import MessageChain

            ok = await self.context.send_message(
                f"{platform}:FriendMessage:{uid}", MessageChain().message(text)
            )
            return ok is not False
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"[chat_rhythm] 私聊 {uid} 发送失败：{type(e).__name__}: {e}")
            return False

    def _dm_seen(self):
        if self._dm_store is None:
            self._dm_store = DN.SeenStore(os.path.join(self._data_dir(), DN.FILE_NAME))
        return self._dm_store

    @staticmethod
    def _data_dir() -> str:
        try:
            from astrbot.api.star import StarTools

            return str(StarTools.get_data_dir(PLUGIN_NAME))
        except Exception:
            try:
                from astrbot.core.utils.astrbot_path import get_astrbot_data_path

                base = get_astrbot_data_path()
            except Exception:
                base = os.path.join(os.getcwd(), "data")
            d = os.path.join(base, "plugin_data", PLUGIN_NAME)
            os.makedirs(d, exist_ok=True)
            return d

    # ---------------------------------------------------------------- 群聊机器人冷却
    # 优先级 1：在 face_convert（0）和 group_chat_plus（-1）之前，拦下的消息不会触发回复。
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE, priority=1)
    async def on_group_message(self, event: AstrMessageEvent):
        try:
            self._unwake_foreign_slash(event)
        except Exception as e:
            logger.warning(f"[chat_rhythm] 斜杠判断出错，放行原消息：{type(e).__name__}: {e}")
        try:
            await self._guard_group(event)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"[chat_rhythm] 机器人冷却出错，放行原消息：{type(e).__name__}: {e}")
            self._release_gathered(event)

    @filter.after_message_sent()
    async def on_message_sent(self, event: AstrMessageEvent):
        try:
            info = self._group_sender(event)
            if info is None:
                return
            g, uid, names, exempt = info
            to_bot = self.guard.is_bot(g, uid, names, self._clock(), exempt)
            self.guard.on_sent(g, self._clock(), to_bot)
            if to_bot:
                logger.info(f"[chat_rhythm] 接了机器人 {uid} 的话，群 {g} 进入冷却")
        except Exception as e:
            logger.warning(f"[chat_rhythm] 记录发送失败：{type(e).__name__}: {e}")

    def _group_sender(self, event):
        """群消息的 (群号, 发送者, 名字们, 是否豁免)；不是群消息、或是她自己发的，返回 None。"""
        if event.is_private_chat():
            return None
        g = str(event.get_group_id() or "")
        uid = str(event.get_sender_id() or "")
        if not g or not uid or uid == str(event.get_self_id()):
            return None
        names = [event.get_sender_name() or ""]
        raw = getattr(event.message_obj, "raw_message", None)
        sender = raw.get("sender") if hasattr(raw, "get") else None
        if hasattr(sender, "get"):
            names += [str(sender.get("card") or ""), str(sender.get("nickname") or "")]
        exempt = uid in self._admins()
        return g, uid, [n for n in names if n], exempt

    def _admins(self) -> set:
        try:
            cfg = self.context.get_config() if self.context is not None else None
            return {str(a).strip() for a in ((cfg or {}).get("admins_id") or [])}
        except Exception:
            return set()

    def _unwake_foreign_slash(self, event) -> None:
        """发给别的机器人的斜杠指令（没命中她的指令、也没叫她）：不让它叫醒模型。
        只改唤醒标记，不拦消息，其他插件照常看得到；group_chat_plus 本来就跳过斜杠消息。"""
        if not self.wake_guard_enable or event.is_private_chat():
            return
        if not getattr(event, "is_at_or_wake_command", False):
            return
        comps = list(getattr(event.message_obj, "message", None) or [])
        self_id = str(event.get_self_id())
        addressed = any(
            self._is_self_at(c, self_id)
            or (type(c).__name__ == "Reply" and str(getattr(c, "sender_id", "")) == self_id)
            for c in comps
        )
        text = WG.first_text(comps)
        handlers = event.get_extra("activated_handlers") if hasattr(event, "get_extra") else None
        if WG.slash_meant_for_others(text, addressed, handlers, SELF_NAMES):
            event.is_at_or_wake_command = False
            event.is_wake = False
            logger.info(f"[chat_rhythm] 斜杠指令不是发给她的，不叫醒：{text[:20]}")

    @staticmethod
    def _is_self_at(c, self_id) -> bool:
        return type(c).__name__ == "At" and str(getattr(c, "qq", "")) == str(self_id)

    async def _guard_group(self, event) -> None:
        if not self.guard.s.enable:
            return
        raw = getattr(event.message_obj, "raw_message", None)
        if not hasattr(raw, "get") or raw.get("post_type") != "message" or raw.get("reach_out_thought"):
            return
        info = self._group_sender(event)
        if info is None:
            return
        g, uid, names, exempt = info
        now = self._clock()
        text = (event.message_str or "").strip()
        self_id = str(event.get_self_id())
        comps = list(getattr(event.message_obj, "message", None) or [])
        addressed = any(
            self._is_self_at(c, self_id)
            or (type(c).__name__ == "Reply" and str(getattr(c, "sender_id", "")) == self_id)
            for c in comps
        )
        self.guard.observe(g, uid, text, addressed, now, exempt)
        if not self.guard.is_bot(g, uid, names, now, exempt):
            self.guard.on_human(g)
            self._attach_note(event, g, now)
            return
        name = names[0] if names else uid
        if self.guard.turns_exhausted(g):
            # 连着接了 max_turns 轮：等真人说话，这期间的话只留说明
            self.guard.hold(g, name, text, now)
            event.stop_event()
            logger.info(f"[chat_rhythm] 已连着接了机器人 {self.guard.s.max_turns} 轮，{uid} 这句等真人说话后再提")
            return
        if not self.guard.should_hold(g, now):
            self._attach_note(event, g, now)
            return
        # 冷却中：攒着，冷却一到由领头消息带着全部内容回一次
        entry = BG.Gathered(name=name, text=text, components=comps, at=now)
        if not self.guard.gather(g, event, entry, is_alive=lambda ev: not ev.is_stopped()):
            event.stop_event()
            logger.info(f"[chat_rhythm] 机器人 {uid} 的话在冷却中，先攒着")
            return
        logger.info(f"[chat_rhythm] 机器人 {uid} 的话在冷却中，攒到冷却结束再一起回")
        while True:
            release = self.guard.release_at(g)
            if release is None or self._clock() >= release:
                break
            if event.is_stopped():
                self.guard.drop_pending(g, event)
                logger.info("[chat_rhythm] 攒着的机器人消息被打断，改成下一条消息里的说明")
                return
            await self._sleep(self.guard.s.tick_seconds)
        self._release_gathered(event)
        self._attach_note(event, g, self._clock())

    def _release_gathered(self, event) -> None:
        """把本群攒下的机器人消息并进领头消息后放行；不是领头就什么都不做。出错也不丢消息。"""
        try:
            g = str(event.get_group_id() or "")
            batch = self.guard.pending.get(g)
            if batch is None or batch[0] is not event:
                return
            self.guard.take_pending(g)
            entries = batch[1]
            if len(entries) < 2:
                return
            from astrbot.api.message_components import Plain
            text, comps = BG.merge_gathered(entries, str(event.get_self_id()), self._is_self_at, Plain)
            event.message_str = text
            event.message_obj.message = comps
            if hasattr(event.message_obj, "message_str"):
                event.message_obj.message_str = text
            logger.info(f"[chat_rhythm] 冷却期间攒了 {len(entries)} 条机器人消息，合在一起回")
        except Exception as e:
            logger.warning(f"[chat_rhythm] 合并攒下的消息失败：{type(e).__name__}: {e}")

    def _attach_note(self, event, g, now) -> None:
        note = self.guard.pop_note(g, now)
        if note:
            self._append_note(event, note)
            logger.info(f"[chat_rhythm] 带上没接的机器人消息说明：{note}")

    @staticmethod
    def _append_note(event, note: str) -> None:
        # group_chat_plus 从消息链取文字，所以说明要加进消息链，message_str 也同步
        event.message_str = ((event.message_str or "") + "\n" + note).strip()
        if hasattr(event.message_obj, "message_str"):
            event.message_obj.message_str = event.message_str
        try:
            from astrbot.api.message_components import Plain
        except ImportError:
            return
        chain = getattr(event.message_obj, "message", None)
        if isinstance(chain, list):
            chain.append(Plain("\n" + note))

    def _absorb(self, event, burst) -> None:
        if len(burst.entries) < 2:
            return
        text, comps = R.merge(burst.entries)
        event.message_str = text
        event.message_obj.message = comps
        if hasattr(event.message_obj, "message_str"):
            event.message_obj.message_str = text
        logger.info(f"[chat_rhythm] 合并了 {len(burst.entries)} 条连发消息，一次回复")

    def _release(self, event) -> None:
        """出错兜底：若本条是领头消息，把已收下的内容并进来后放行，不丢消息。"""
        try:
            burst = self.state.bursts.get(event.unified_msg_origin)
            if burst is not None and burst.leader == event:
                self.state.take(event.unified_msg_origin)
                self._absorb(event, burst)
        except Exception:
            pass
