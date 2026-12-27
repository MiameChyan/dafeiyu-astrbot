"""一次性修正线上设置（2026-12）。AstrBot 停着时运行；默认只列出要改什么，加 --apply 才写。

用法：python repair_settings.py <数据卷目录> <插件配置目录> [--apply]
可重复运行：已经改好的项不会再动。写之前每个文件都留一份带时间的备份，不打印任何密钥。

1. 硅基流动的 key 已失效：知识库的向量模型改用本机 bge-m3（同一个模型，旧向量可以直接用，
   2026-12-27 实测新旧向量余弦平均 0.99），并去掉硅基流动的重排。
2. 打开文件日志，重建容器后还能查。
3. 群聊图片先转成文字描述，她没接话的图之后也答得上来。
4. group_chat_plus 跳过点号指令。
"""

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

LOCAL_EMBEDDING = "ollama_bge-m3"
CHAT_MODEL = "deepseek/deepseek-flash"


def read(path):
    raw = path.read_bytes()
    return json.loads(raw.decode("utf-8-sig")), raw.startswith(b"\xef\xbb\xbf")


def write(path, data, bom, stamp):
    shutil.copy2(path, path.with_name(f"{path.name}.bak_before_repair_{stamp}"))
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8-sig" if bom else "utf-8")
    temp.replace(path)


def put(node, key, value, label, changes):
    if node.get(key) != value:
        changes.append(f"{label}{key}：{node.get(key)!r} → {value!r}")
        node[key] = value


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    main_path = args.data / "cmd_config.json"
    gcp_path = args.config / "astrbot_plugin_group_chat_plus_config.json"
    kb_path = args.data / "knowledge_base" / "kb.db"
    for path in (main_path, gcp_path, kb_path):
        if not path.is_file():
            raise SystemExit(f"找不到 {path}，没有做任何改动")

    config, main_bom = read(main_path)
    providers = {p["id"] for p in config["provider"] if p.get("enable")}
    for needed in (LOCAL_EMBEDDING, CHAT_MODEL):
        if needed not in providers:
            raise SystemExit(f"主配置里没有启用 {needed}，没有做任何改动")
    main_changes, gcp_changes = [], []
    put(config, "log_file_enable", True, "主配置 ", main_changes)
    context = config["provider_ltm_settings"]
    put(context, "image_caption", True, "群聊上下文 ", main_changes)
    put(context, "image_caption_provider_id", CHAT_MODEL, "群聊上下文 ", main_changes)
    gcp, gcp_bom = read(gcp_path)
    prefixes = gcp["command_prefixes"]
    put(gcp, "command_prefixes", prefixes + [p for p in (".", "。") if p not in prefixes], "group_chat_plus ", gcp_changes)

    db = sqlite3.connect(kb_path)
    try:
        rows = db.execute(
            "SELECT kb_id,kb_name,embedding_provider_id,rerank_provider_id FROM knowledge_bases "
            "WHERE embedding_provider_id='siliconflow_bge-m3' OR rerank_provider_id LIKE 'siliconflow%'"
        ).fetchall()
        changes = main_changes + gcp_changes + [
            f"知识库「{name}」：向量 {embedding} → {LOCAL_EMBEDDING}，重排 {rerank} → 不用"
            for _, name, embedding, rerank in rows
        ]
        print("\n".join(changes) or "都已经改好了")
        if not args.apply or not changes:
            return 0
        if rows:
            with sqlite3.connect(kb_path.with_name(f"kb.db.bak_before_repair_{stamp}")) as copy:
                db.backup(copy)
            copy.close()
            with db:
                for kb_id, *_ in rows:
                    db.execute(
                        "UPDATE knowledge_bases SET embedding_provider_id=?,rerank_provider_id=NULL WHERE kb_id=?",
                        (LOCAL_EMBEDDING, kb_id),
                    )
    finally:
        db.close()
    if main_changes:
        write(main_path, config, main_bom, stamp)
    if gcp_changes:
        write(gcp_path, gcp, gcp_bom, stamp)
    print("已写入")
    return 0


if __name__ == "__main__":
    sys.exit(main())
