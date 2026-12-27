# -*- coding: utf-8 -*-
"""chat_rhythm 群聊机器人冷却回归。

跑法：python -m unittest discover -s tests -p "test_bot_guard.py"
沿用 test_chat_rhythm 里的 AstrBot 空壳和已加载的插件模块。QQ 号全是假的。
"""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_chat_rhythm as base  # noqa: E402

BG = base.bot_guard
main = base.main

GROUP = "20001"
SELF = "90000"
ADMIN = "10000"
BOT = "30001"
HUMAN = "40001"


def settings(**kw):
    return BG.GuardSettings(**kw)


class At:
    def __init__(self, qq):
        self.qq = qq


class Reply:
    def __init__(self, sender_id):
        self.sender_id = sender_id


# ---------------------------------------------------------------- 纯逻辑
class DetectTests(unittest.TestCase):
    def test_name_keywords(self):
        kws = ["bot", "机器人", "骰娘", "AI"]
        self.assertTrue(BG.name_matches(["小骰娘"], kws))
        self.assertTrue(BG.name_matches(["MyBot"], kws), "长英文词按子串匹配，不分大小写")
        self.assertTrue(BG.name_matches(["某某 AI"], kws))
        self.assertFalse(BG.name_matches(["Kai", "Maiko"], kws), "AI 要独立成词")
        self.assertFalse(BG.name_matches(["茗雨酱", ""], kws))
        self.assertFalse(BG.name_matches([], kws))

    def test_at_burst_scores_once_per_window(self):
        g = BG.BotGuard(settings())
        for t in (0, 10, 20):
            g.observe(GROUP, BOT, "嗯", True, t)
        self.assertEqual(g.score(GROUP, BOT, 20), 1, "60 秒内第 3 次 @ 加 1 分")
        g.observe(GROUP, BOT, "嗯", True, 30)
        self.assertEqual(g.score(GROUP, BOT, 30), 1, "同一个窗口只加一次")
        for t in (85, 90, 95):
            g.observe(GROUP, BOT, "嗯", True, t)
        self.assertEqual(g.score(GROUP, BOT, 95), 2)
        self.assertFalse(g.is_bot(GROUP, BOT, ["Whale"], 95), "保守：两轮还不够")
        for t in (160, 165, 170):
            g.observe(GROUP, BOT, "嗯", True, t)
        self.assertTrue(g.is_bot(GROUP, BOT, ["Whale"], 170), "第三轮认定")

    def test_two_at_is_not_enough(self):
        g = BG.BotGuard(settings())
        g.observe(GROUP, HUMAN, "在吗", True, 0)
        g.observe(GROUP, HUMAN, "在吗", True, 5)
        self.assertFalse(g.is_bot(GROUP, HUMAN, ["路人"], 5))

    def test_spread_out_ats_never_burst(self):
        g = BG.BotGuard(settings())
        for t in (0, 70, 140, 210):
            g.observe(GROUP, HUMAN, "x", True, t)
        self.assertEqual(g.score(GROUP, HUMAN, 210), 0)

    def test_fast_reply_after_her_message(self):
        g = BG.BotGuard(settings())
        g.on_sent(GROUP, 100, to_bot=False)
        g.observe(GROUP, BOT, "这是一条三十个字左右的很长很长很长很长的回复内容啊啊", False, 102)
        self.assertEqual(g.score(GROUP, BOT, 102), 1)
        g.observe(GROUP, HUMAN, "好", False, 101)
        self.assertEqual(g.score(GROUP, HUMAN, 101), 0, "短句打得快很正常")
        g.observe(GROUP, HUMAN, "这是一条三十个字左右的很长很长很长很长的回复内容啊啊", False, 130)
        self.assertEqual(g.score(GROUP, HUMAN, 130), 0, "隔太久不算")

    def test_score_expires(self):
        g = BG.BotGuard(settings(flag_ttl_seconds=1800))
        for t in (0, 10, 20, 70, 80, 90, 160, 165, 170):
            g.observe(GROUP, BOT, "嗯", True, t)
        self.assertTrue(g.is_bot(GROUP, BOT, [], 170))
        self.assertFalse(g.is_bot(GROUP, BOT, [], 2000), "30 分钟没新的可疑行为就解除")

    def test_lists_and_exemption(self):
        g = BG.BotGuard(settings(always_ids=[HUMAN], never_ids=[BOT]))
        self.assertTrue(g.is_bot(GROUP, HUMAN, [], 0))
        self.assertFalse(g.is_bot(GROUP, BOT, ["骰娘"], 0), "一定不是 > 昵称")
        g2 = BG.BotGuard(settings())
        for t in (0, 1, 2, 70, 71, 72):
            g2.observe(GROUP, ADMIN, "x", True, t, exempt=True)
        self.assertFalse(g2.is_bot(GROUP, ADMIN, ["bot"], 72, exempt=True), "搭档永远不算")
        self.assertEqual(g2.score(GROUP, ADMIN, 72), 0)

    def test_groups_are_independent(self):
        g = BG.BotGuard(settings())
        for t in (0, 1, 2, 70, 71, 72, 140, 141, 142):
            g.observe(GROUP, BOT, "x", True, t)
        self.assertTrue(g.is_bot(GROUP, BOT, [], 142))
        self.assertFalse(g.is_bot("20002", BOT, [], 142))


class CooldownTests(unittest.TestCase):
    def test_cooldown_and_turn_cap(self):
        g = BG.BotGuard(settings(cooldown_seconds=120, max_turns=2))
        self.assertFalse(g.should_hold(GROUP, 0), "没回过就放行")
        g.on_sent(GROUP, 0, to_bot=True)
        self.assertTrue(g.should_hold(GROUP, 60))
        self.assertFalse(g.should_hold(GROUP, 120), "冷却到点放行")
        g.on_sent(GROUP, 130, to_bot=True)
        self.assertTrue(g.should_hold(GROUP, 1000), "连着两轮，要等真人说话")
        g.on_human(GROUP)
        self.assertFalse(g.should_hold(GROUP, 1000))

    def test_default_unlimited_turns(self):
        g = BG.BotGuard(settings())
        self.assertEqual((g.s.cooldown_seconds, g.s.max_turns), (30.0, 0))
        for i in range(10):
            g.on_sent(GROUP, i * 100, to_bot=True)
        self.assertFalse(g.turns_exhausted(GROUP))
        self.assertTrue(g.should_hold(GROUP, 929))
        self.assertFalse(g.should_hold(GROUP, 930))
        self.assertEqual(g.release_at(GROUP), 930)

    def test_gather_leader_and_dead_leader(self):
        g = BG.BotGuard(settings())

        def e(t):
            return BG.Gathered("W", t, [], 0)
        self.assertTrue(g.gather(GROUP, "L1", e("a")))
        self.assertFalse(g.gather(GROUP, "L2", e("b")))
        self.assertTrue(g.gather(GROUP, "L3", e("c"), is_alive=lambda ev: ev != "L1"), "旧领头死了就换人")
        self.assertIn("“a”“b”", g.pop_note(GROUP, 1), "旧领头攒的话转成说明，不丢")
        g.drop_pending(GROUP, "别人")
        self.assertIsNotNone(g.take_pending(GROUP), "不是领头不能清")

    def test_merge_gathered(self):
        P = base.Plain
        at = At(SELF)
        entries = [BG.Gathered("W", "第一句", [at, P("第一句")], 0),
                   BG.Gathered("W", "第二句", [At(SELF), Reply(SELF), P("第二句"), "IMG"], 1)]
        text, comps = BG.merge_gathered(entries, SELF, main.ChatRhythmPlugin._is_self_at, P)
        self.assertEqual(text, "第一句\n第二句")
        self.assertIs(comps[0], at, "只留最前面一个 @ 她")
        self.assertEqual(sum(isinstance(c, At) for c in comps), 1)
        self.assertEqual(sum(isinstance(c, Reply) for c in comps), 1)
        self.assertIn("IMG", comps)
        self.assertEqual(comps[-1].text, text, "消息链里的文字和 message_str 一致")
        text2, _ = BG.merge_gathered(entries + [BG.Gathered("X", "我也说", [], 2)], SELF,
                                     main.ChatRhythmPlugin._is_self_at, P)
        self.assertEqual(text2, "W：第一句\nW：第二句\nX：我也说", "不止一个人时带名字")

    def test_reply_to_human_does_not_start_cooldown(self):
        g = BG.BotGuard(settings())
        g.on_sent(GROUP, 0, to_bot=False)
        self.assertFalse(g.should_hold(GROUP, 1))

    def test_note(self):
        g = BG.BotGuard(settings(note_ttl_seconds=600))
        self.assertEqual(g.pop_note(GROUP, 0), "")
        for i, t in enumerate(["往外。", "不是查账，是从查账的地方走掉。", "[At:1] 换行\n测试", "第四句"]):
            g.hold(GROUP, "Whaloid", t, i)
        note = g.pop_note(GROUP, 10)
        self.assertTrue(note.startswith("[刚才 Whaloid 又说了 4 句，你没接："), note)
        self.assertNotIn("往外", note, "只列最后 3 句")
        self.assertIn("“第四句”", note)
        self.assertNotIn("\n", note)
        self.assertEqual(note.count("["), 1, "片段里的方括号要换掉，免得像系统标记")
        self.assertEqual(g.pop_note(GROUP, 11), "", "说一次就清掉")

    def test_note_multi_speaker_and_ttl(self):
        g = BG.BotGuard(settings(note_ttl_seconds=600))
        g.hold(GROUP, "A", "很早的话", 0)
        g.hold(GROUP, "A", "x" * 50, 700)
        g.hold(GROUP, "B", "y", 701)
        note = g.pop_note(GROUP, 710)
        self.assertIn("A、B 又说了 2 句", note, "过期的不算")
        self.assertIn("A“" + "x" * 30 + "…”", note)
        self.assertIn("B“y”", note)

    def test_settings_from_config(self):
        s = BG.GuardSettings.from_config({"bot_cooldown_seconds": "abc", "bot_max_turns": 0,
                                          "bot_name_keywords": "bot", "bot_never_ids": [123, " "]})
        self.assertEqual(s.cooldown_seconds, 30.0, "非法值回落到默认 30 秒")
        self.assertEqual(s.max_turns, 0, "0 = 不限")
        self.assertEqual(BG.GuardSettings.from_config({"bot_max_turns": -5}).max_turns, 0)
        self.assertEqual(s.name_keywords, ["bot", "机器人", "骰娘", "AI"])
        self.assertEqual(s.never_ids, ["123"])
        self.assertTrue(BG.GuardSettings.from_config(None).enable)


# ---------------------------------------------------------------- 插件入口
class Ctx:
    def get_config(self):
        return {"admins_id": [ADMIN]}


class GEv(base.Ev):
    def __init__(self, text, sender, name="", comps=None, card="", raw_extra=None):
        super().__init__(text, umo=f"default:GroupMessage:{GROUP}", private=False)
        raw = {"post_type": "message", "message": [], "sender": {"nickname": name, "card": card}}
        raw.update(raw_extra or {})
        self.message_obj.raw_message = raw
        self.message_obj.message = list(comps if comps is not None else [base.Plain(text)])
        self._sender, self._name = sender, name

    def get_group_id(self):
        return GROUP

    def get_sender_id(self):
        return self._sender

    def get_sender_name(self):
        return self._name

    def get_self_id(self):
        return SELF


def at_me(text):
    return [At(SELF), base.Plain(text)]


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.clock = base.FakeClock()
        self.plugin = main.ChatRhythmPlugin(Ctx(), {})
        self.plugin._clock = self.clock
        self.plugin._sleep = self.clock.sleep

    async def advance(self, seconds, step=0.5):
        for _ in range(int(round(seconds / step))):
            self.clock.t += step
            for _ in range(5):
                await asyncio.sleep(0)

    def go(self, coro):
        return asyncio.run(coro)

    def start(self, ev):
        return asyncio.ensure_future(self.plugin.on_group_message(ev))

    async def replied(self, ev):
        await self.plugin.on_message_sent(ev)

    def test_cooldown_gathers_then_replies_once_with_everything(self):
        async def run():
            e0 = GEv("嗯。", BOT, "某某骰娘", at_me("嗯。"))
            await self.start(e0)
            self.assertFalse(e0.is_stopped(), "没在冷却，照常放行")
            await self.replied(e0)                       # t=0 她回了 -> 冷却到 30 秒
            await self.advance(5)
            e1 = GEv("第一句", BOT, "某某骰娘", at_me("第一句"))
            t1 = self.start(e1)
            await self.advance(1)
            self.assertFalse(t1.done(), "领头在等冷却结束")
            e2 = GEv("第二句", BOT, "某某骰娘", at_me("第二句"))
            await self.start(e2)
            e3 = GEv("第三句", BOT, "某某骰娘", [base.Plain("第三句")])
            await self.start(e3)
            self.assertTrue(e2.is_stopped() and e3.is_stopped(), "后来的交给领头")
            await self.advance(20)
            self.assertFalse(t1.done(), "冷却结束前不放")
            await self.advance(5)
            await t1
            return e1
        e1 = self.go(run())
        self.assertFalse(e1.is_stopped())
        self.assertEqual(e1.message_str, "第一句\n第二句\n第三句")
        chain = e1.message_obj.message
        self.assertIsInstance(chain[0], At, "合并后仍然 @ 她")
        self.assertEqual(chain[-1].text, e1.message_str)

    def test_single_gathered_message_passes_unchanged_after_wait(self):
        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            await self.advance(10)
            e1 = GEv("b", BOT, "XBot", at_me("b"))
            t1 = self.start(e1)
            await self.advance(10)
            self.assertFalse(t1.done())
            await self.advance(11)
            await t1
            return e1
        e1 = self.go(run())
        self.assertFalse(e1.is_stopped())
        self.assertEqual(e1.message_str, "b")

    def test_unlimited_turns_by_default(self):
        async def run():
            stopped = []
            for i in range(5):
                ev = GEv(f"x{i}", BOT, "XBot")
                await self.start(ev)
                stopped.append(ev.is_stopped())
                await self.replied(ev)
                await self.advance(31)
            return stopped
        self.assertEqual(self.go(run()), [False] * 5, "冷却过了就接，不限轮数")

    def test_turn_cap_when_configured(self):
        self.plugin = main.ChatRhythmPlugin(Ctx(), {"bot_max_turns": 2})
        self.plugin._clock = self.clock
        self.plugin._sleep = self.clock.sleep

        async def run():
            for i in range(2):
                ev = GEv(f"x{i}", BOT, "XBot")
                await self.start(ev)
                await self.replied(ev)
                await self.advance(31)
            capped = GEv("第三轮", BOT, "XBot")
            await self.start(capped)
            human = GEv("我来了", HUMAN, "路人")
            await self.start(human)
            after = GEv("又来", BOT, "XBot")
            await self.start(after)
            return capped, human, after
        capped, human, after = self.go(run())
        self.assertTrue(capped.is_stopped())
        self.assertIn("[刚才 XBot 又说了 1 句，你没接：“第三轮”]", human.message_str)
        self.assertFalse(after.is_stopped(), "真人说话后重新计数")

    def test_human_during_cooldown_is_untouched(self):
        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            h = GEv("我插一句", HUMAN, "路人", at_me("我插一句"))
            await self.start(h)
            return h
        h = self.go(run())
        self.assertFalse(h.is_stopped())
        self.assertEqual(h.message_str, "我插一句")

    def test_leader_stopped_while_waiting_turns_into_note(self):
        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            e1 = GEv("被打断的", BOT, "XBot")
            t1 = self.start(e1)
            await self.advance(1)
            e1.stop_event()
            await self.advance(1)
            await t1
            h = GEv("人来了", HUMAN, "路人")
            await self.start(h)
            return h
        h = self.go(run())
        self.assertIn("“被打断的”", h.message_str)
        self.assertIn("被打断的", h.message_obj.message[-1].text, "说明也进消息链")

    def test_behavior_detection_is_conservative(self):
        async def run():
            out = []
            for t in [0, 10, 20, 70, 80, 90]:
                self.clock.t = t
                ev = GEv("话", BOT, "Whale·Net", at_me("话"))
                await self.start(ev)
                out.append(ev.is_stopped())
                if not ev.is_stopped():
                    await self.replied(ev)
            return out
        self.assertEqual(self.go(run()), [False] * 6, "两轮连续 @ 还不认定，全部照常放行")
        self.assertFalse(self.plugin.guard.is_bot(GROUP, BOT, ["Whale·Net"], 90))
        self.assertNotIn(GROUP, self.plugin.guard.last_bot_reply)

    def test_admin_never_throttled(self):
        async def run():
            for t in range(9):
                self.clock.t = t
                ev = GEv("x", ADMIN, "bot 测试号", at_me("x"))
                await self.start(ev)
                self.assertFalse(ev.is_stopped())
                await self.replied(ev)
        self.go(run())
        self.assertNotIn(GROUP, self.plugin.guard.last_bot_reply)

    def test_ignores_self_thought_and_non_message(self):
        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            evs = [GEv("x", BOT, "XBot", raw_extra={"reach_out_thought": True}),
                   GEv("我自己发的", SELF, "XBot"),
                   GEv("", BOT, "XBot", raw_extra={"post_type": "notice"})]
            for ev in evs:
                await self.start(ev)
            return evs
        self.assertFalse(any(e.is_stopped() for e in self.go(run())))

    def test_reply_component_counts_as_addressing(self):
        async def run():
            for t in (0, 10, 20):
                self.clock.t = t
                await self.start(GEv("嗯", BOT, "Whale", [Reply(SELF), base.Plain("嗯")]))
        self.go(run())
        self.assertEqual(self.plugin.guard.score(GROUP, BOT, 20), 1)

    def test_disabled(self):
        self.plugin = main.ChatRhythmPlugin(Ctx(), {"bot_guard_enable": False})
        self.plugin._clock = self.clock

        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            e1 = GEv("b", BOT, "XBot")
            await self.start(e1)
            return e1
        self.assertFalse(self.go(run()).is_stopped())

    def test_errors_pass_message_through(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        self.plugin.guard.observe = boom
        self.plugin.guard.on_sent = boom

        async def run():
            ev = GEv("a", BOT, "XBot")
            await self.start(ev)
            await self.replied(ev)  # 不抛出
            return ev
        self.assertFalse(self.go(run()).is_stopped())

    def test_error_while_waiting_releases_merged(self):
        async def run():
            e0 = GEv("a", BOT, "XBot")
            await self.start(e0)
            await self.replied(e0)
            e1 = GEv("一", BOT, "XBot")
            t1 = self.start(e1)
            await self.advance(1)
            await self.start(GEv("二", BOT, "XBot"))

            async def bad_sleep(_):
                raise RuntimeError("tick")
            self.plugin._sleep = bad_sleep
            await self.advance(1)
            await t1
            return e1
        e1 = self.go(run())
        self.assertFalse(e1.is_stopped())
        self.assertEqual(e1.message_str, "一\n二", "出错也把攒下的并进来放行，不丢")

    def test_private_chat_unaffected(self):
        ev = base.Ev("你好")
        asyncio.run(self.plugin.on_group_message(ev))
        self.assertFalse(ev.is_stopped())
        self.assertEqual(ev.message_str, "你好")

    def test_old_private_handler_ignores_group(self):
        ev = GEv("群里", HUMAN, "路人")
        asyncio.run(self.plugin.on_message(ev))
        self.assertFalse(ev.is_stopped())
        self.assertEqual(ev.message_str, "群里")

    def test_no_context_means_no_admins(self):
        self.assertEqual(main.ChatRhythmPlugin(None, {})._admins(), set())


if __name__ == "__main__":
    unittest.main()
