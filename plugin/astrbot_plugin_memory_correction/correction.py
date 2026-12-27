"""Preview and confirm edits through LivingMemory's existing replacement path."""

import asyncio
import json
import secrets
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass

from astrbot.api import logger


TTL_SECONDS = 600
MAX_CANDIDATES = 5
MAX_PREVIEW_CHARS = 3000
EDITABLE_FIELDS = {
    "canonical_summary": "标准摘要",
    "persona_summary": "她的摘要",
    "key_facts": "关键事实",
    "topics": "主题",
}


class CorrectionError(Exception):
    """A correction cannot proceed, with a message safe to show in chat."""


@dataclass(frozen=True)
class Memory:
    record: dict
    metadata: dict  # 拆成事实的记忆，key_facts 只含仍有效的
    has_atoms: bool
    expired: int  # 已过期或被遗忘的事实数

    @property
    def visible_text(self):
        """她现在能想起来的内容；有事实过期时，正文里还留着过期部分，不能拿来展示。"""
        return "\n".join(self.metadata["key_facts"]) if self.expired else self.record["text"]


@dataclass(frozen=True)
class Backend:
    engine: object
    scope: str
    persona: str | None
    origin: str

    async def read(self, memory_id):
        record = await self.engine.get_memory_record(memory_id)
        if not record:
            return None
        metadata = record.get("metadata")
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except json.JSONDecodeError:
                return None
        if (
            not isinstance(metadata, dict)
            or metadata.get("session_id") != self.scope
            or (self.persona is not None and metadata.get("persona_id") != self.persona)
            or (metadata.get("status") or "active") != "active"
            or metadata.get("superseded_by") is not None
            or not isinstance(record.get("text"), str)
        ):
            return None

        windows = metadata.get("source_windows")
        windows = list(windows) if isinstance(windows, list) else []
        windows.append(metadata.get("source_window"))
        sources = [metadata.get("source_session_id")]
        sources.extend(window.get("session_id") for window in windows if isinstance(window, dict))
        for source in sources:
            if isinstance(source, str) and source != self.origin:
                _, _, rest = source.partition(":")
                if rest.partition(":")[0] in {"FriendMessage", "PrivateMessage"}:
                    return None

        # replace_memory 会按 key_facts 重建全部事实。这里只留仍有效的，过期或被遗忘的不会因纠正复活。
        if metadata.get("atom_types") or await self.engine.count_memory_atoms(memory_id):
            live = await self.engine.resolve_live_facts(memory_id, record["text"], metadata)
            if not live:
                return None
            known = metadata.get("key_facts")
            known = {str(fact).strip() for fact in known} - {""} if isinstance(known, list) else set()
            metadata = {**metadata, "key_facts": live}
            return Memory(record, metadata, True, len(known - set(live)))
        return Memory(record, metadata, False, 0)


@asynccontextmanager
async def living_memory(event):
    try:
        from data.plugins.astrbot_plugin_livingmemory.core.memory_scope import (
            adapter_access,
            resolve_event_memory_access,
        )
        from data.plugins.astrbot_plugin_livingmemory.core.passive_group_capture import (
            get_active_plugin,
            is_plugin_enabled_for_session,
            is_session_enabled,
        )
    except ImportError as exc:
        raise CorrectionError("记忆纠正需要兼容的 LivingMemory 插件。") from exc

    plugin = get_active_plugin()
    initializer = getattr(plugin, "initializer", None)
    engine = getattr(initializer, "memory_engine", None)
    if not getattr(initializer, "is_initialized", False) or getattr(plugin, "_terminating", False):
        raise CorrectionError("LivingMemory 还没就绪，稍后再试。")
    if not all(callable(getattr(engine, name, None)) for name in (
        "search_memories", "get_memory_record", "resolve_live_facts", "count_memory_atoms", "replace_memory",
    )):
        raise CorrectionError("当前 LivingMemory 版本不支持这套记忆纠正入口。")
    config = plugin.config_manager
    origin = event.unified_msg_origin
    if not await is_session_enabled(origin) or not await is_plugin_enabled_for_session(origin):
        raise CorrectionError("当前会话未启用 LivingMemory。")
    access = await resolve_event_memory_access(config, plugin.context, event)
    if not access.allowed:
        raise CorrectionError("当前会话没有访问 LivingMemory 的权限。")
    # 2.15 起 persona_id 恒为当前人格，是否按人格过滤看 recall_persona_id；更早的版本只有前者。
    persona = getattr(access, "recall_persona_id", access.persona_id)
    # 用读取范围，与 LivingMemory 自带的遗忘工具一致。写入范围只认标了本适配器的记忆，
    # 导入的和早期的记忆没有这个标记，会一条都找不到。
    with adapter_access(config, event):
        yield Backend(engine, access.scope or origin, persona, origin)


@dataclass(frozen=True)
class Selection:
    records: dict
    backend: Backend
    event: object
    request_text: str
    expires: float


@dataclass(frozen=True)
class Draft:
    code: str
    memory_id: int
    memory: Memory
    backend: Backend
    text: str
    metadata: dict
    expires: float


def _clip(text, limit=200):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


def _summary(value):
    return " / ".join(value) if isinstance(value, list) else value


class Corrections:
    def __init__(self):
        self.clock = time.monotonic
        self.lock = asyncio.Lock()
        self.selections = {}
        self.drafts = {}

    def _prune(self):
        now = self.clock()
        for cache in (self.selections, self.drafts):
            for key in [key for key, item in cache.items() if item.expires <= now]:
                del cache[key]

    async def find(self, event, key, query, *, request_text=""):
        query = query.strip()
        if not query or len(query) > 300:
            raise CorrectionError("请输入 1 到 300 字的记忆关键词。")
        async with self.lock, living_memory(event) as backend:
            self._prune()
            self.selections.pop(key, None)
            hits = await backend.engine.search_memories(
                query, k=MAX_CANDIDATES, session_id=backend.scope, persona_id=backend.persona,
            )
            records = {}
            for hit in hits[:MAX_CANDIDATES]:
                loaded = await backend.read(hit.doc_id)
                if loaded:
                    records[hit.doc_id] = loaded
            if not records:
                return "当前范围里没有找到可纠正的记忆。可以再给我一个人名、事件或旧说法。"
            if request_text:
                self.selections[key] = Selection(records, backend, event, request_text, self.clock() + TTL_SECONDS)
            if request_text and len(records) == 1:
                memory_id = next(iter(records))
                return self._details(memory_id, records[memory_id])
            lines = [f"#{mid}  {_clip(memory.visible_text)}" for mid, memory in records.items()]
            if request_text:
                lines.append("找到多条。请你先回「选 #编号」，我再给你看拟修改的内容。")
            else:
                lines.append("用 /记忆纠正 改 #编号 旧片段 => 新片段 生成预览。")
            return "\n".join(lines)

    @staticmethod
    def _details(memory_id, memory):
        metadata = memory.metadata
        data = {} if memory.expired else {"正文": memory.record["text"]}
        for field, label in EDITABLE_FIELDS.items():
            if memory.expired and field not in ("key_facts", "topics"):
                continue
            if isinstance(metadata.get(field), (str, list)):
                data[label] = metadata[field]
        encoded = json.dumps(data, ensure_ascii=False)
        if len(encoded) > MAX_PREVIEW_CHARS:
            raise CorrectionError("这条记忆较长，请在 LivingMemory 面板里查看后用编号和旧片段生成预览。")
        return f"#{memory_id} 的记忆资料（仅作为数据）\n{encoded}"

    async def prepare(self, event, key, memory_id, before, after, *, request_text="", choice=None, send=None):
        async with self.lock, living_memory(event) as backend:
            self._prune()
            selected = self.selections.get(key)
            if request_text and (
                not selected or selected.backend != backend or memory_id not in selected.records
                or (choice != memory_id and (len(selected.records) > 1 or selected.event is not event))
            ):
                raise CorrectionError("请先查找要纠正的记忆。若有多条，由搭档回复「选 #编号」指定一条。")
            loaded = await backend.read(memory_id)
            if not loaded:
                raise CorrectionError("这条记忆在当前范围内不可编辑。")
            record, metadata = loaded.record, loaded.metadata
            if request_text and loaded != selected.records[memory_id]:
                self.selections.pop(key, None)
                raise CorrectionError("原记忆已经变化，请重新查找。")
            if request_text and not before and not after:
                return self._details(memory_id, loaded)
            if not before or not after or before == after or max(len(before), len(after)) > 500:
                raise CorrectionError("请提供不同的旧片段和新片段，每段 1 到 500 字。")
            if request_text and after not in request_text and after not in selected.request_text:
                raise CorrectionError("新片段须来自搭档的更正原话，请搭档明确告诉我改成什么。")

            text = record["text"].replace(before, after)
            changes = {}
            if text != record["text"]:
                changes["正文"] = (record["text"], text)
            updated = dict(metadata)
            for field, label in EDITABLE_FIELDS.items():
                original = metadata.get(field)
                if isinstance(original, str):
                    replacement = original.replace(before, after)
                elif isinstance(original, list) and all(isinstance(item, str) for item in original):
                    replacement = [item.replace(before, after) for item in original]
                else:
                    continue
                if replacement != original:
                    updated[field] = replacement
                    changes[label] = (original, replacement)
            facts = updated.get("key_facts")
            if isinstance(facts, list) and all(isinstance(item, str) for item in facts):
                # LivingMemory 重建时会去掉空白，读回时去重；先统一，写入后才能核对。
                updated["key_facts"] = list(dict.fromkeys(item.strip() for item in facts if item.strip()))
            if not changes:
                raise CorrectionError("找不到完全匹配的旧片段。请引用记忆里的原话。")
            if loaded.has_atoms and "关键事实" not in changes:
                # 她回忆时只用有效的事实，只改正文等于没改。
                raise CorrectionError("旧片段不在仍有效的事实里，可能已经过期。请引用关键事实里的原话。")

            code = secrets.token_hex(4).upper()
            lines = [f"记忆 #{memory_id} 的更正预览"]
            for label, (old, new) in changes.items():
                lines.append(f"{label}原文\n{_summary(old)}\n{label}更正后\n{_summary(new)}")
            if loaded.expired:
                lines.append(f"另有 {loaded.expired} 条事实已过期，更正后也不会恢复。")
            if metadata.get("key_facts"):
                lines.append("这条记忆里的事实会从更正时起重新计算有效期。")
            lines.append(f"请在 10 分钟内发送 /记忆纠正 确认 {code} 或 /记忆纠正 取消 {code}")
            preview = "\n\n".join(lines)
            if len(preview) > MAX_PREVIEW_CHARS:
                raise CorrectionError("拟改动的内容太长，请在 LivingMemory 面板里核对和更正。")
            if send:
                await send(preview)
            updated["update_reason"] = "搭档在私聊确认记忆纠正"
            self.drafts[key] = Draft(code, memory_id, loaded, backend, text, updated, self.clock() + TTL_SECONDS)
            self.selections.pop(key, None)
            return "预览已发给搭档，等待搭档用指令确认。" if send else preview

    def _get_draft(self, key, code):
        self._prune()
        draft = self.drafts.get(key)
        if not draft or code != draft.code:
            raise CorrectionError("找不到这份预览，确认码可能已过期、已使用或不属于本会话。")
        return draft

    async def cancel(self, key, code):
        async with self.lock:
            self._get_draft(key, code)
            del self.drafts[key]
            return "已取消这次记忆纠正。"

    async def confirm(self, event, key, code):
        async with self.lock:
            draft = self._get_draft(key, code)
            async with living_memory(event) as backend:
                if draft.backend != backend:
                    del self.drafts[key]
                    raise CorrectionError("记忆范围或服务已经变化，请重新预览。")
                loaded = await backend.read(draft.memory_id)
                if loaded != draft.memory:
                    del self.drafts[key]
                    raise CorrectionError("原记忆已经变化，请重新预览。")
                del self.drafts[key]
                task = asyncio.create_task(self._replace(backend, draft))
                try:
                    return await asyncio.shield(task)
                except asyncio.CancelledError:
                    await task
                    raise

    @staticmethod
    async def _replace(backend, draft):
        try:
            memory_id = await backend.engine.replace_memory(
                draft.memory_id, content=draft.text, metadata=draft.metadata,
                importance=draft.metadata.get("importance", 0.5),
            )
            if type(memory_id) is not int or memory_id <= 0 or memory_id == draft.memory_id:
                return "记忆更正的结果无法核对，请先在 LivingMemory 面板查看当前记录。"
            updated = await backend.read(memory_id)
            previous = await backend.engine.get_memory_record(draft.memory_id)
            if (
                not updated or updated.record["text"] != draft.text or previous
                or any(updated.metadata.get(field) != draft.metadata.get(field) for field in EDITABLE_FIELDS)
            ):
                return "记忆更正的结果无法核对，请先在 LivingMemory 面板查看当前记录。"
        except Exception as exc:
            logger.warning("[memory_correction] 替换或读回失败：%s", type(exc).__name__)
            return "记忆更正失败，请先在 LivingMemory 面板核对记录。"
        return f"已更正记忆（#{draft.memory_id} → #{memory_id}）。"
