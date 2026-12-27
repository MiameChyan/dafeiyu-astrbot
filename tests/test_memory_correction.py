"""Run the registered chat entries against an isolated LivingMemory stand-in."""

import ast
import asyncio
import copy
import importlib.util
import json
import os
import sqlite3
import sys
import time
import types
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch


PLUGIN = Path(__file__).resolve().parents[1] / "plugin" / "astrbot_plugin_memory_correction"
ORIGIN = "qq:FriendMessage:10001"
SCOPE = "livingmemory:global"


class StubStar:
    def __init__(self, context):
        self.context = context


class StubChain:
    def message(self, text):
        return text


def decorated(label):
    def register(value=None, **kwargs):
        def wrap(func):
            setattr(func, label, value if value is not None else kwargs)
            return func
        return wrap
    return register


class Event:
    def __init__(self, text, *, owner="10001", group="", thought=False):
        self.role = "admin"
        self.owner = owner
        self.group = group
        self.thought = thought
        self.unified_msg_origin = f"qq:FriendMessage:{owner}"
        self.message_str = "[搭档] " + text
        self.message_obj = types.SimpleNamespace(raw_message={"raw_message": text})
        self.sent = []

    def get_sender_id(self):
        return self.owner

    def get_self_id(self):
        return "90001"

    def get_group_id(self):
        return self.group

    def is_private_chat(self):
        return not self.group

    def get_extra(self, key):
        return self.thought if key == "reach_out_thought" else None

    async def send(self, text):
        self.sent.append(text)

    def plain_result(self, text):
        return text


class FakeEngine:
    def __init__(self):
        self.records = {}
        self.hits = []
        self.writes = []
        self.fail = False
        self.atoms = {}
        self.adapters = None  # 当前允许的适配器；None 表示不限

    def add(self, memory_id, *, scope=SCOPE, persona="fish", source=ORIGIN, adapter="qq"):
        metadata = {
            "session_id": scope,
            "persona_id": persona,
            "source_session_id": source,
            "adapter_id": adapter,
            "key_facts": ["守卫由小张扮演", "另有一盏灯"],
            "canonical_summary": "守卫是小张演的",
            "persona_summary": "我记得小张演守卫",
        }
        self.records[memory_id] = {
            "id": memory_id,
            "text": "小张演守卫。另有一盏灯。",
            "metadata": json.dumps(metadata, ensure_ascii=False),
            "doc_id": f"test-{memory_id}",
            "created_at": 1,
            "updated_at": 1,
        }
        self.hits.append(memory_id)

    async def search_memories(self, query, k, session_id, persona_id):
        self.query = (query, k, session_id, persona_id)
        return [types.SimpleNamespace(doc_id=mid) for mid in self.hits]

    async def get_memory_record(self, mid):
        record = self.records.get(mid)
        if record and self.adapters is not None and json.loads(record["metadata"]).get("adapter_id") not in self.adapters:
            return None
        return copy.deepcopy(record)

    async def count_memory_atoms(self, mid):
        return self.atoms.get(mid, (0, []))[0]

    async def resolve_live_facts(self, mid, content, metadata):
        return self.atoms.get(mid, (0, [content]))[1] or None

    async def replace_memory(self, mid, *, content, metadata, importance):
        await asyncio.sleep(0)
        if self.fail:
            raise RuntimeError("internal error with private contents")
        self.writes.append((mid, content, copy.deepcopy(metadata), importance))
        record = self.records.pop(mid)
        new_id = 1000 + mid
        # 与真实实现一致：按 key_facts 重建全部事实，全部重新有效。
        if self.atoms.pop(mid, None):
            facts = [fact.strip() for fact in metadata["key_facts"] if fact.strip()]
            self.atoms[new_id] = (len(facts), list(dict.fromkeys(facts)))
        self.records[new_id] = {
            **record, "id": new_id, "text": content, "metadata": json.dumps(metadata),
        }
        self.hits = [new_id if found == mid else found for found in self.hits]
        return new_id


def module(name, **attrs):
    value = types.ModuleType(name)
    vars(value).update(attrs)
    return value


class MemoryCorrectionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.engine = FakeEngine()
        context = types.SimpleNamespace(get_config=lambda: {"admins_id": ["10001", "10002"]})
        initializer = types.SimpleNamespace(is_initialized=True, memory_engine=self.engine)
        self.living = types.SimpleNamespace(initializer=initializer, config_manager={}, context=context)
        self.scope = SCOPE
        self.allowed = True
        self.enabled = True
        self.recall_persona = "fish"

        async def resolve(config, context, event):
            return types.SimpleNamespace(
                allowed=self.allowed, scope=self.scope, persona_id="fish", recall_persona_id=self.recall_persona)

        async def enabled(origin):
            return self.enabled

        @contextmanager
        def adapter(config, event, *, write=False):
            self.engine.adapters = ("qq",) if write else None
            try:
                yield
            finally:
                self.engine.adapters = None

        fake_filter = types.SimpleNamespace(
            command=decorated("command_name"), llm_tool=decorated("tool_name"),
            on_llm_request=decorated("llm_request"),
        )
        modules = {
            "astrbot.api": module("astrbot.api", logger=types.SimpleNamespace(warning=lambda *a: None)),
            "astrbot.api.event": module("astrbot.api.event", AstrMessageEvent=Event,
                                        MessageChain=StubChain, filter=fake_filter),
            "astrbot.api.event.filter": module("astrbot.api.event.filter",
                PermissionType=types.SimpleNamespace(ADMIN="admin"), permission_type=decorated("permission")),
            "astrbot.api.star": module("astrbot.api.star", Context=object, Star=StubStar,
                                       register=lambda *a: lambda cls: cls),
        }
        prefix = "data.plugins.astrbot_plugin_livingmemory.core"
        modules[f"{prefix}.passive_group_capture"] = module(
            f"{prefix}.passive_group_capture", get_active_plugin=lambda: self.living,
            is_session_enabled=enabled, is_plugin_enabled_for_session=enabled,
        )
        modules[f"{prefix}.memory_scope"] = module(
            f"{prefix}.memory_scope", resolve_event_memory_access=resolve, adapter_access=adapter,
        )
        dependency_patch = patch.dict(sys.modules, modules)
        dependency_patch.start()
        self.addCleanup(dependency_patch.stop)
        package_name = "_test_memory_correction_plugin"
        sys.modules[package_name] = module(package_name, __path__=[str(PLUGIN)])
        spec = importlib.util.spec_from_file_location(package_name + ".main", PLUGIN / "main.py")
        main = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = main
        spec.loader.exec_module(main)
        self.main = main
        self.plugin = main.MemoryCorrectionPlugin(context)

    async def command(self, text, **kwargs):
        return [result async for result in self.plugin.memory_correction_command(Event(text, **kwargs))][0]

    async def draft(self, memory_id=42):
        text = await self.command(f"/记忆纠正 改 #{memory_id} 小张 => 阿澈")
        self.assertIn("小张演守卫", text)
        self.assertIn("阿澈演守卫", text)
        return text.rsplit("/记忆纠正 确认 ", 1)[1].split()[0]

    async def test_natural_preview_requires_typed_confirmation_then_fresh_search_sees_edit(self):
        self.engine.add(42)
        turn = Event("你记反了，守卫是阿澈演的")
        self.assertEqual(self.plugin.memory_correction_command.command_name, "记忆纠正")
        found = await self.plugin.memory_correction(turn, query="守卫")
        self.assertIn("小张", found)
        await self.plugin.memory_correction(turn, memory_id=42, before="小张", after="阿澈")
        preview = turn.sent[-1]
        self.assertIn("阿澈演守卫", preview)
        self.assertIn("守卫由阿澈扮演", preview)
        self.assertEqual(self.engine.writes, [])
        code = preview.rsplit("/记忆纠正 确认 ", 1)[1].split()[0]
        first, second = await asyncio.gather(*[self.command(f"/记忆纠正 确认 {code}") for _ in range(2)])
        self.assertEqual(sum("已更正" in reply for reply in (first, second)), 1)
        self.assertEqual(len(self.engine.writes), 1)
        self.assertNotIn(42, self.engine.records)
        metadata = self.engine.writes[0][2]
        self.assertEqual(metadata["persona_summary"], "我记得阿澈演守卫")
        self.assertEqual(metadata["key_facts"], ["守卫由阿澈扮演", "另有一盏灯"])
        fresh = await self.plugin.memory_correction(Event("帮我更正记忆，确认谁演守卫"), query="扮演守卫的人")
        self.assertIn("阿澈", fresh)
        self.assertNotIn("小张", fresh)

    async def test_groups_thoughts_other_owners_and_other_scopes_cannot_preview_or_commit(self):
        self.engine.add(42)
        self.engine.add(43, persona="other")
        self.engine.add(44, scope="isolated")
        self.engine.add(45, source="qq:FriendMessage:90002")
        request = "你记错了，守卫是阿澈"
        for event in (Event(request, group="55"), Event(request, thought=True), Event(request, owner="guest")):
            self.assertNotIn("小张", await self.plugin.memory_correction(event, query="守卫"))
        result = await self.command("/记忆纠正 查 守卫")
        for hidden in ("#43", "#44", "#45"):
            self.assertNotIn(hidden, result)
            self.assertNotIn("小张", await self.command(f"/记忆纠正 改 {hidden} 小张 => 阿澈"))
        code = await self.draft()
        await self.command(f"/记忆纠正 确认 {code}", owner="10002")
        await self.command(f"/记忆纠正 确认 {code}", group="55")
        self.scope = "isolated"
        await self.command(f"/记忆纠正 确认 {code}")
        self.assertEqual(self.engine.writes, [])

    async def test_ambiguity_cancellation_expiry_and_preview_conflict(self):
        self.engine.add(42)
        self.engine.add(43)
        turn = Event("你记反了，守卫是阿澈演的")
        found = await self.plugin.memory_correction(turn, query="守卫")
        self.assertIn("#42", found)
        self.assertIn("#43", found)
        await self.plugin.memory_correction(turn, memory_id=42, before="小张", after="阿澈")
        self.assertEqual(turn.sent, [])
        choice = Event("选 #43")
        await self.plugin.memory_correction(choice, memory_id=43, before="小张", after="阿澈")
        self.assertIn("#43", choice.sent[-1])
        code = await self.draft()
        self.assertIn("已取消", await self.command(f"/记忆纠正 取消 {code}"))
        self.assertNotIn("已更正", await self.command(f"/记忆纠正 确认 {code}"))
        with patch.object(self.plugin.corrections, "clock", return_value=0):
            code = await self.draft()
        with patch.object(self.plugin.corrections, "clock", return_value=3600):
            self.assertNotIn("已更正", await self.command(f"/记忆纠正 确认 {code}"))
        code = await self.draft()
        self.engine.records[42]["updated_at"] = 2
        self.assertIn("已经变化", await self.command(f"/记忆纠正 确认 {code}"))
        self.assertEqual(self.engine.writes, [])

    async def test_failure_and_fully_expired_memory_do_not_replace(self):
        self.engine.add(42)
        self.engine.atoms[42] = (2, [])
        self.assertNotIn("小张", await self.command("/记忆纠正 查 守卫"))
        self.assertNotIn("确认", await self.command("/记忆纠正 改 #42 小张 => 阿澈"))
        self.engine.atoms.clear()
        code = await self.draft()
        self.engine.fail = True
        failed = await self.command(f"/记忆纠正 确认 {code}")
        self.assertIn("失败", failed)
        self.assertNotIn("internal error", failed)
        self.assertIn(42, self.engine.records)
        self.assertEqual(self.engine.writes, [])

    async def test_candidates_belong_to_the_request_and_access_is_rechecked(self):
        self.engine.add(42)
        text = "你记反了，守卫是阿澈演的"
        turn = Event(text)
        await self.plugin.memory_correction(turn, query="守卫")
        unrelated = Event("我在讲一个故事，不用改记忆")
        another_turn = Event(text)
        for event in (unrelated, another_turn):
            await self.plugin.memory_correction(event, memory_id=42, before="小张", after="阿澈")
            self.assertEqual(event.sent, [])
        invented = await self.plugin.memory_correction(turn, memory_id=42, before="小张", after="未知人")
        self.assertIn("更正原话", invented)
        self.assertEqual(turn.sent, [])
        preview = await self.plugin.memory_correction(turn, memory_id=42, before="小张", after="阿澈")
        self.assertIn("等待", preview)
        code = turn.sent[-1].rsplit("/记忆纠正 确认 ", 1)[1].split()[0]
        self.enabled = False
        self.assertIn("未启用", await self.command(f"/记忆纠正 确认 {code}"))
        self.enabled = True
        self.allowed = False
        self.assertIn("权限", await self.command(f"/记忆纠正 确认 {code}"))
        self.assertEqual(self.engine.writes, [])

    async def test_memory_without_adapter_mark_can_be_corrected(self):
        # 导入的和早期的记忆没有 adapter_id；线上现有的全是这种。
        self.engine.add(42, adapter=None)
        code = await self.draft()
        self.assertIn("已更正", await self.command(f"/记忆纠正 确认 {code}"))

    async def test_live_facts_can_be_corrected_without_reviving_expired_ones(self):
        self.engine.add(42)
        self.engine.atoms[42] = (2, ["守卫由小张扮演"])
        turn = Event("你记错啦，守卫是阿澈演的")
        for shown in (await self.command("/记忆纠正 查 守卫"), await self.plugin.memory_correction(turn, query="守卫")):
            self.assertIn("守卫由小张扮演", shown)
            self.assertNotIn("一盏灯", shown)
        preview = await self.command("/记忆纠正 改 #42 小张 => 阿澈")
        self.assertIn("1 条事实已过期", preview)
        self.assertIn("重新计算有效期", preview)
        code = preview.rsplit("/记忆纠正 确认 ", 1)[1].split()[0]
        self.assertIn("已更正", await self.command(f"/记忆纠正 确认 {code}"))
        self.assertEqual(self.engine.writes[0][2]["key_facts"], ["守卫由阿澈扮演"])
        self.assertEqual(self.engine.atoms[1042], (1, ["守卫由阿澈扮演"]))

    async def test_expired_text_cannot_be_corrected_on_its_own(self):
        self.engine.add(42)
        self.engine.atoms[42] = (2, ["守卫由小张扮演"])
        self.assertIn("已经过期", await self.command("/记忆纠正 改 #42 一盏灯 => 两盏灯"))

    async def test_fact_expiring_after_preview_needs_a_new_preview(self):
        self.engine.add(42)
        self.engine.atoms[42] = (2, ["守卫由小张扮演", "另有一盏灯"])
        code = await self.draft()
        self.engine.atoms[42] = (2, ["守卫由小张扮演"])
        self.assertIn("已经变化", await self.command(f"/记忆纠正 确认 {code}"))
        self.assertEqual(self.engine.writes, [])

    async def test_duplicate_facts_do_not_block_or_fail_verification(self):
        self.engine.add(42)
        metadata = json.loads(self.engine.records[42]["metadata"])
        metadata["key_facts"] = ["守卫由小张扮演", "守卫由小张扮演 ", "守卫由阿澈扮演"]
        self.engine.records[42]["metadata"] = json.dumps(metadata, ensure_ascii=False)
        self.engine.atoms[42] = (3, ["守卫由小张扮演", "守卫由阿澈扮演"])
        code = await self.draft()
        self.assertIn("已更正", await self.command(f"/记忆纠正 确认 {code}"))

    async def test_persona_filter_follows_the_recall_setting(self):
        self.engine.add(43, persona="other")
        self.assertNotIn("#43", await self.command("/记忆纠正 查 守卫"))
        self.recall_persona = None
        self.assertIn("#43", await self.command("/记忆纠正 查 守卫"))

    def test_spoken_corrections_are_recognised(self):
        for text in ("你记反了，守卫是阿澈演的", "你记错啦", "大肥鱼你记错了", "大肥鱼，你好像记错了", "你搞错了，守卫是阿澈",
                     "你记错人了", "那次你记错了", "你是不是记混了", "你把守卫和店主搞混了", "帮我纠正一下记忆"):
            self.assertTrue(self.main.INTENT.match(text), text)
        for text in ("我记错了", "你没记错", "你记错没关系", "我好像搞错了", "他说你记错了", "你记得守卫是谁吗"):
            self.assertFalse(self.main.INTENT.match(text), text)


LIVING = Path(os.environ.get("LIVINGMEMORY_DIR") or
              Path(__file__).resolve().parents[1] / "deploy-windows/data/plugins/astrbot_plugin_livingmemory")


class Cursor:
    """让标准库 sqlite3 的游标能按 aiosqlite 的方式使用。"""

    def __init__(self, cursor):
        self.cursor = cursor

    def __await__(self):
        async def ready():
            return self
        return ready().__await__()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def fetchone(self):
        return self.cursor.fetchone()

    async def fetchall(self):
        return self.cursor.fetchall()


@unittest.skipUnless((LIVING / "core/memory_scope.py").is_file(), "本机没有安装 LivingMemory（可用 LIVINGMEMORY_DIR 指定）")
class RealLivingMemoryContractTest(unittest.IsolatedAsyncioTestCase):
    """用已安装的 LivingMemory 源码核对替身没有写错：作用域、可见性、事实有效期都跑真实代码。"""

    def setUp(self):
        api = module("astrbot.api", logger=types.SimpleNamespace(warning=lambda *a, **k: None))
        patcher = patch.dict(sys.modules, {"astrbot": module("astrbot"), "astrbot.api": api})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.scope = self.load("_real_memory_scope", LIVING / "core/memory_scope.py")
        self.correction = self.load("_memory_correction_core", PLUGIN / "correction.py")
        env = {"asyncio": asyncio, "time": time, "logger": api.logger, "adapter_visible": self.scope.adapter_visible,
               "safe_json_dict": lambda raw: json.loads(raw) if isinstance(raw, str) else raw or {}}
        wanted = {
            "memory_engine_recall.py": {"get_memory_record"},
            "memory_engine_agentic.py": {"resolve_live_facts", "count_memory_atoms", "_agentic_atom_rows", "_agentic_live_rows"},
        }
        for name, functions in wanted.items():
            found = set()
            for node in ast.walk(ast.parse((LIVING / "core/managers" / name).read_text(encoding="utf-8"))):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in functions:
                    found.add(node.name)
                    node.decorator_list = []
                    future = ast.parse("from __future__ import annotations").body
                    exec(compile(ast.Module([*future, node], []), name, "exec"), env)
            self.assertEqual(found, functions)
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript(
            "CREATE TABLE documents(id,doc_id,text,metadata,created_at,updated_at);"
            "CREATE TABLE memory_atoms(id INTEGER PRIMARY KEY,parent_memory_id,content,status,expires_at);")

        async def has_atoms(engine):
            return True

        engine = type("Engine", (), {
            "db_connection": types.SimpleNamespace(execute=lambda sql, args=(): Cursor(self.db.execute(sql, args))),
            "_agentic_has_atom_table": has_atoms, "_agentic_live_rows": staticmethod(env["_agentic_live_rows"]),
            **{name: env[name] for name in ("get_memory_record", "resolve_live_facts", "count_memory_atoms", "_agentic_atom_rows")},
        })()
        self.backend = self.correction.Backend(engine, SCOPE, "fish", ORIGIN)
        metadata = {"session_id": SCOPE, "persona_id": "fish", "status": "active", "key_facts": ["甲", "乙"]}
        self.db.execute("INSERT INTO documents VALUES(1,'d','甲。乙。',?,1,1)", (json.dumps(metadata),))

    def load(self, name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        loaded = importlib.util.module_from_spec(spec)
        patcher = patch.dict(sys.modules, {name: loaded})
        patcher.start()
        self.addCleanup(patcher.stop)
        spec.loader.exec_module(loaded)
        return loaded

    async def read(self, **scope):
        event = types.SimpleNamespace(get_platform_id=lambda: "qq", unified_msg_origin=ORIGIN)
        with self.scope.adapter_access({"filtering_settings": {"shared_adapter_ids": []}}, event, **scope):
            return await self.backend.read(1)

    def atoms(self, *rows):
        self.db.execute("DELETE FROM memory_atoms")
        self.db.executemany("INSERT INTO memory_atoms(parent_memory_id,content,status,expires_at) VALUES(1,?,?,?)",
                            [(text, status, time.time() + seconds) for text, status, seconds in rows])

    async def test_unmarked_memory_is_visible_only_in_the_read_scope(self):
        self.assertIsNone(await self.read(write=True))
        self.assertEqual((await self.read()).record["text"], "甲。乙。")

    async def test_only_live_facts_are_kept(self):
        self.atoms(("甲", "active", 60), ("乙", "active", -60))
        memory = await self.read()
        self.assertEqual((memory.metadata["key_facts"], memory.expired, memory.visible_text), (["甲"], 1, "甲"))
        self.atoms(("甲", "active", 60), ("甲", "active", 60), ("乙", "active", 60))
        self.assertEqual((await self.read()).expired, 0)
        self.atoms(("甲", "forgotten", 60), ("乙", "active", -60))
        self.assertIsNone(await self.read())

    def test_access_exposes_the_recall_persona(self):
        self.assertIn("recall_persona_id", self.scope.EventMemoryAccess.__dataclass_fields__)


if __name__ == "__main__":
    unittest.main()
