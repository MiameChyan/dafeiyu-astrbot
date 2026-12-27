# -*- coding: utf-8 -*-
"""白名单补丁 whitelist_check_stage.py 的回归测试，不依赖 AstrBot。

起因（2026-12-07）：线上 id_whitelist 开着但是空的，等于谁都放行；她被拉进的任何群
都能叫醒她、被 LivingMemory 记下来。搭档要白名单只管群，私聊照常（好友都是搭档同意
才加上的）。原版白名单一旦不为空就会挡掉名单外的所有私聊，所以打了这个补丁：
环境变量 DAFEIYU_WHITELIST_PRIVATE_PASS 打开时，私聊不受白名单限制。

跑法：python -m unittest tests.test_whitelist_stage
"""
import asyncio
import enum
import importlib.util
import os
import sys
import types
import unittest
from contextlib import contextmanager
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH = os.path.join(ROOT, "deploy", "patches", "whitelist_check_stage.py")
ENV = "DAFEIYU_WHITELIST_PRIVATE_PASS"


class MessageType(enum.Enum):
    GROUP_MESSAGE = "GroupMessage"
    FRIEND_MESSAGE = "FriendMessage"
    OTHER_MESSAGE = "OtherMessage"


class FakeLogger:
    def __init__(self):
        self.lines = []

    def info(self, msg, *a, **k):
        self.lines.append(msg)

    debug = warning = info


@contextmanager
def stub_modules(stubs):
    saved = {name: sys.modules.get(name) for name in stubs}
    sys.modules.update(stubs)
    try:
        yield
    finally:
        for name, old in saved.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


def module(name, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    return m


def load_stage(logger):
    pkg = "astrbot.core.pipeline"
    stubs = {
        "astrbot": module("astrbot", __path__=[]),
        "astrbot.core": module("astrbot.core", __path__=[], logger=logger),
        "astrbot.core.platform": module("astrbot.core.platform", __path__=[]),
        "astrbot.core.platform.astr_message_event": module(
            "astrbot.core.platform.astr_message_event", AstrMessageEvent=object),
        "astrbot.core.platform.message_type": module(
            "astrbot.core.platform.message_type", MessageType=MessageType),
        pkg: module(pkg, __path__=[]),
        pkg + ".context": module(pkg + ".context", PipelineContext=object),
        pkg + ".stage": module(pkg + ".stage", Stage=object, register_stage=lambda c: c),
        pkg + ".whitelist_check": module(pkg + ".whitelist_check", __path__=[]),
    }
    with stub_modules(stubs):
        spec = importlib.util.spec_from_file_location(pkg + ".whitelist_check.stage", PATCH)
        mod = importlib.util.module_from_spec(spec)
        mod.__package__ = pkg + ".whitelist_check"
        spec.loader.exec_module(mod)
    return mod


class FakeEvent:
    def __init__(self, kind, umo, group_id="", role="member", platform="aiocqhttp"):
        self.kind = kind
        self.unified_msg_origin = umo
        self.group_id = group_id
        self.role = role
        self.platform = platform
        self.stopped = False

    def get_message_type(self):
        return self.kind

    def get_group_id(self):
        return self.group_id

    def get_platform_name(self):
        return self.platform

    def stop_event(self):
        self.stopped = True


def group(gid, role="member"):
    return FakeEvent(MessageType.GROUP_MESSAGE, f"default:GroupMessage:{gid}", gid, role)


def friend(uid, role="member"):
    return FakeEvent(MessageType.FRIEND_MESSAGE, f"default:FriendMessage:{uid}", "", role)


class WhitelistPatchTests(unittest.TestCase):
    def make(self, whitelist=("111", "222"), env="1", enabled=True):
        self.logger = FakeLogger()
        mod = load_stage(self.logger)
        stage = mod.WhitelistCheckStage()
        cfg = {"platform_settings": {
            "enable_id_white_list": enabled,
            "id_whitelist": list(whitelist),
            "wl_ignore_admin_on_group": True,
            "wl_ignore_admin_on_friend": True,
            "id_whitelist_log": True,
        }}
        environ = {} if env is None else {ENV: env}
        with mock.patch.dict(os.environ, environ, clear=False):
            if env is None:
                os.environ.pop(ENV, None)
            asyncio.run(stage.initialize(types.SimpleNamespace(astrbot_config=cfg)))
        return stage

    def verdict(self, stage, event):
        asyncio.run(stage.process(event))
        return "stopped" if event.stopped else "passed"

    # -- 打开后：私聊放行，群只放名单里的

    def test_private_chat_passes_when_switch_on(self):
        stage = self.make()
        self.assertEqual(self.verdict(stage, friend("999")), "passed")

    def test_unlisted_group_is_still_stopped(self):
        stage = self.make()
        self.assertEqual(self.verdict(stage, group("333")), "stopped")

    def test_listed_group_passes(self):
        stage = self.make()
        self.assertEqual(self.verdict(stage, group("111")), "passed")

    def test_admin_in_unlisted_group_still_exempt(self):
        stage = self.make()
        self.assertEqual(self.verdict(stage, group("333", role="admin")), "passed")

    def test_other_message_types_are_not_waved_through(self):
        stage = self.make()
        ev = FakeEvent(MessageType.OTHER_MESSAGE, "default:OtherMessage:1")
        self.assertEqual(self.verdict(stage, ev), "stopped")

    # -- 开关的取值

    def test_switch_accepts_common_truthy_values(self):
        for v in ("1", "true", "TRUE", " yes ", "on"):
            self.assertEqual(self.verdict(self.make(env=v), friend("9")), "passed", v)

    def test_switch_off_or_missing_keeps_original_behaviour(self):
        for v in (None, "", "0", "false", "no"):
            self.assertEqual(self.verdict(self.make(env=v), friend("9")), "stopped", v)

    def test_listed_private_session_passes_even_with_switch_off(self):
        stage = self.make(whitelist=("default:FriendMessage:9",), env="0")
        self.assertEqual(self.verdict(stage, friend("9")), "passed")

    # -- 原版保留的行为

    def test_empty_whitelist_passes_everything(self):
        stage = self.make(whitelist=())
        self.assertEqual(self.verdict(stage, group("333")), "passed")

    def test_disabled_whitelist_passes_everything(self):
        stage = self.make(enabled=False)
        self.assertEqual(self.verdict(stage, group("333")), "passed")

    def test_blank_entries_do_not_count(self):
        stage = self.make(whitelist=("", "  "))
        self.assertEqual(self.verdict(stage, group("333")), "passed")


class WiringTests(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(ROOT, "deploy-windows", "compose.yaml"), encoding="utf-8") as f:
            self.compose = f.read()

    def test_windows_compose_mounts_whitelist_patch(self):
        self.assertIn(
            "../deploy/patches/whitelist_check_stage.py:/AstrBot/astrbot/core/pipeline/whitelist_check/stage.py:ro",
            self.compose,
        )

    def test_windows_compose_turns_private_pass_on_by_default(self):
        self.assertIn(f"- {ENV}=${{{ENV}:-1}}", self.compose)


if __name__ == "__main__":
    unittest.main()
