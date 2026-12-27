# -*- coding: utf-8 -*-
"""chat_rhythm 斜杠误唤醒回归：发给别的机器人的 /指令 不叫醒她。

跑法：python -m unittest discover -s tests -p "test_wake_guard.py"
沿用 test_chat_rhythm / test_bot_guard 的空壳。QQ 号全是假的。
"""
import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_chat_rhythm as base  # noqa: E402
import test_bot_guard as tbg  # noqa: E402

main = base.main
WG = base.wake_guard
P = base.Plain


class CommandFilter:
    pass


class RegexFilter:
    pass


class EventMessageTypeFilter:
    pass


class Handler:
    def __init__(self, *filters):
        self.event_filters = list(filters)


ALL_HANDLER = Handler(EventMessageTypeFilter())   # 每条消息都会激活的普通监听
CMD_HANDLER = Handler(CommandFilter())             # 比如 /授权


class WEv(tbg.GEv):
    def __init__(self, comps, handlers=(ALL_HANDLER,), woken=True, sender=tbg.HUMAN):
        text = "".join(getattr(c, "text", "") for c in comps)
        super().__init__(text.lstrip("/").strip(), sender, "路人", comps)
        self.is_at_or_wake_command = woken
        self.is_wake = True
        self._extra = {"activated_handlers": list(handlers)}

    def get_extra(self, key=None, default=None):
        return self._extra.get(key, default)


class PureTests(unittest.TestCase):
    def test_first_text_skips_at_and_reply(self):
        self.assertEqual(WG.first_text([tbg.At("1"), tbg.Reply("2"), P("  "), P(" /今日运势 ")]), "/今日运势")
        self.assertEqual(WG.first_text([]), "")

    def test_rules(self):
        self.assertTrue(WG.slash_meant_for_others("/今日运势", False, [ALL_HANDLER]))
        self.assertTrue(WG.slash_meant_for_others("  /今日猪猪", False, None))
        self.assertFalse(WG.slash_meant_for_others("今日运势", False, []), "不是斜杠开头不管")
        self.assertFalse(WG.slash_meant_for_others("/今日运势", True, []), "@ 了她就是叫她")
        self.assertFalse(WG.slash_meant_for_others("/授权 123", False, [ALL_HANDLER, CMD_HANDLER]), "命中她的指令")
        self.assertFalse(WG.slash_meant_for_others("/摸鱼", False, [Handler(RegexFilter())]))
        self.assertFalse(WG.slash_meant_for_others("/大肥鱼 在吗", False, [], ("大肥鱼",)), "提到她的名字")


class HandlerTests(unittest.TestCase):
    def setUp(self):
        self.plugin = main.ChatRhythmPlugin(tbg.Ctx(), {})

    def run_ev(self, ev):
        asyncio.run(self.plugin.on_group_message(ev))
        return ev

    def test_foreign_slash_is_unwoken_but_not_stopped(self):
        ev = self.run_ev(WEv([P("/今日运势")]))
        self.assertFalse(ev.is_at_or_wake_command, "不交给模型")
        self.assertFalse(ev.is_wake)
        self.assertFalse(ev.is_stopped(), "消息不拦，别的插件照常看得到")

    def test_own_command_keeps_wake(self):
        ev = self.run_ev(WEv([P("/授权 123")], handlers=(ALL_HANDLER, CMD_HANDLER)))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_at_her_with_slash_keeps_wake(self):
        ev = self.run_ev(WEv([tbg.At(tbg.SELF), P("/今日运势")]))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_reply_to_her_with_slash_keeps_wake(self):
        ev = self.run_ev(WEv([tbg.Reply(tbg.SELF), P("/今日运势")]))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_name_keeps_wake(self):
        ev = self.run_ev(WEv([P("/伽拉忒亚 你今天运势怎样")]))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_not_woken_untouched(self):
        ev = WEv([P("/今日猪猪")], woken=False)
        ev.is_wake = True
        self.run_ev(ev)
        self.assertTrue(ev.is_wake, "本来就没叫醒的不动")

    def test_plain_message_untouched(self):
        ev = self.run_ev(WEv([P("今天运势如何")]))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_private_chat_untouched(self):
        ev = WEv([P("/今日运势")])
        ev._private = True
        self.run_ev(ev)
        self.assertTrue(ev.is_at_or_wake_command)

    def test_disabled(self):
        self.plugin = main.ChatRhythmPlugin(tbg.Ctx(), {"wake_guard_enable": False})
        ev = self.run_ev(WEv([P("/今日运势")]))
        self.assertTrue(ev.is_at_or_wake_command)

    def test_error_leaves_wake_alone(self):
        ev = WEv([P("/今日运势")])

        def boom(*a, **k):
            raise RuntimeError("x")
        ev.get_extra = boom
        self.run_ev(ev)
        self.assertTrue(ev.is_at_or_wake_command, "出错一律放行原样")
        self.assertFalse(ev.is_stopped())

    def test_bot_guard_still_runs_after(self):
        # 斜杠判断之后，机器人冷却照常工作：名字带 bot 的发 /xx 也会被记录，不会因为前面的判断短路
        ev = self.run_ev(WEv([P("/今日猪猪")], sender=tbg.BOT))
        self.assertFalse(ev.is_at_or_wake_command)
        self.assertFalse(ev.is_stopped())


if __name__ == "__main__":
    unittest.main()
