# 📜 更新日志

## 未发布 · 记忆纠正插件（2026-12-28）

- 新插件 `astrbot_plugin_memory_correction`：搭档在私聊里说「你记反了……」或用 `/记忆纠正`，先看更正前后的预览，亲自发确认码后才写入 LivingMemory。群聊和其他人不能用。
- 读取用 LivingMemory 的读取范围。备份里的 24 条记忆都没有适配器标记，用写入范围一条都找不到。
- 部分事实过期的记忆也能纠正，只保留仍有效的事实，过期的不会恢复；有效期从更正时重新计算，预览里会写明。
- 人格过滤改看 2.15 的 `recall_persona_id`；「你记错啦」「你好像记错了」「你搞错了」等说法也能识别。
- 验证：测试包含用已安装的 LivingMemory 2.15.0 源码核对可见性和有效期（没装时跳过）。还没在真实 AstrBot 上跑过写入。

## 未发布 · 安全关闭时自动备份数据卷（2026-12-22）

- 起因：2026-12-16 清理 Docker 数据时，数据卷 `dafeiyu-astrbot-data` 和镜像一起被删，聊天记录、长期记忆、知识库、主配置和跑团库都没了。此前的数据库备份大多放在同一个卷里，没有 Docker 之外的副本。
- `daily.ps1` 关闭流程：AstrBot 正常退出后、退出 Docker 前，把数据卷和宿主机的 `data/config`、`data/plugins` 打包到 `deploy-windows/backups/`（`.env` 的 `BACKUP_DIR` 可改），校验通过才替换和清理，保留最近 7 个有备份的日子。动漫资料包可重新下载，不备份。
- 备份失败会报错，旧备份不动、保留 Docker；AstrBot 被强杀或数据卷不存在时不备份。
- 启动前补备份（2026-12-27）：没走安全关闭（直接关机、Docker 崩溃）就没有备份，所以 `daily.ps1` 启动时在 `compose up` 之前检查一次，AstrBot 没在运行、上次停止后又没备份过，就补一份。
  - 判断：最近一份自动备份的修改时间晚于容器的 `State.FinishedAt`（都按 UTC 比）就跳过。容器不存在、`FinishedAt` 是零值或缺失、早于 `StartedAt`、没有备份、备份时间在未来，都当作没备份过。
  - 文件名是 `dafeiyu-data-日期-时分秒-startup.tgz`，不覆盖当天已有的备份；单独保留最近 3 份，不占关闭备份的 7 天。两种清理都只认各自的完整文件名，手动放的文件不动。
  - 容器在运行时绝不打包；打包期间她被别处启动，这份就丢弃。补备份失败只警告，照常启动。卷内的 `-wal`/`-shm` 原样打包，不改库文件。
  - compose 的 astrbot 从 `restart: unless-stopped` 改为 `on-failure`：原来异常关机后 Docker 一启动就先把她拉起来，来不及备份。现在只打开 Docker Desktop 不会让她上线，必须用 `启动大肥鱼.ps1`；下次启动会按新配置重建容器。
- 启动时检查本机 Ollama，没开就打开它；打不开只提醒。长期记忆和知识库都靠它算向量。
- `deploy-windows/repair_settings.py`：一次性修正线上设置。硅基流动 key 失效后，热梗词典的向量改用本机 bge-m3（旧向量余弦平均 0.99，不用重建），两个知识库去掉重排；打开文件日志、群聊图片描述（`deepseek-flash`）；group_chat_plus 跳过点号指令。默认只列出改动，`--apply` 才写，写前留备份。
  - 验证：`tests/test_windows_lifecycle.py` 新增 7 项（在旧 `daily.ps1` 上全部失败），Docker 是模拟的，没有在真实数据卷上跑过启动备份。
- 恢复步骤见 `deploy-windows/日常启停.md`。真实数据卷上的备份和恢复要等重建后验证。

## 未发布 · 白名单只管群 + 首次私聊通知搭档（chat_rhythm v1.3.0、白名单补丁，2026-12-07）

- 起因：复盘 11-15～11-29 线上数据。AstrBot 的 `enable_id_white_list` 开着、名单却是空的，等于谁都放行：她被拉进的任何群里 @她、叫“大肥鱼”、发 `/` 开头的消息都能叫醒她，LivingMemory 也会把这些群记进全局记忆；陌生人私聊她也回。搭档的决定：白名单放 4 个群；私聊照常（好友都是搭档同意才加上的），但有人第一次私聊时要先告诉搭档。
- 核心补丁 `deploy/patches/whitelist_check_stage.py`（v4.29.0 原文件加两处）：环境变量 `DAFEIYU_WHITELIST_PRIVATE_PASS` 打开时，私聊不受白名单限制。原版名单一旦不为空就会挡掉名单外所有私聊。AstrBot 加载配置时会删掉它不认识的键，所以开关走环境变量；compose 默认打开并挂载补丁。白名单为空时行为与原版相同。LivingMemory 的被动群捕获自己会按 AstrBot 白名单过滤群，名单外的群不会被记住。
- chat_rhythm v1.3.0 新增 `dm_notice.py`：私聊优先级 2 的处理器（在 face_convert 和私聊合并之前）。有人第一次私聊时，先给 `admins_id` 里的 QQ 号发“X（号码）第一次来私聊我了”，再照常回；同一个人以后不再通知。记录在插件数据目录 `dm_seen.json`，通知没发出去就不记、下次再试；文件坏了移到 `.corrupt-<时间>` 后从空记录开始。搭档本人、她自己、念头消息、输入状态通知都不算。群临时会话（OpenQQ 的 `sub_type` 为 `group`，不是好友）直接不理（`block_temp_session`，默认开）。开关 `dm_notify_enable`（默认开）。
- 海豹骰子不受影响：骰子在唤醒阶段就分流了，早于白名单。
- 验证：新增 `tests/test_whitelist_stage.py` 13 项（换回原版文件时私聊放行的 2 项失败）；`tests/test_chat_rhythm.py` 新增首次私聊 16 项（在旧 main.py 上 15 项报错）。全量 475 项，跳过 5 项。
- 部署步骤（需搭档授权，从 main）：复制 chat_rhythm 到 `deploy-windows/data/plugins/`；`cmd_config.json` 的 `platform_settings.id_whitelist` 填 4 个群号（先备份）；用 `启动大肥鱼.ps1` 启动，`compose up` 会因为新挂载重建容器。
- 线上（2026-12-08）：从 main（`aaa6427`）部署。部署前核对线上 chat_rhythm 与 v1.2.0 源码逐字一致，旧插件备份到数据卷 `plugins_backup_20261208_access_guard/`；复制后逐文件比对一致。`cmd_config.json` 备份为 `cmd_config.json.bak_before_whitelist_20261208` 后，`id_whitelist` 填入 4 个群（`enable_id_white_list` 原本就开着，管理员豁免保持开），读回一致。`docker compose config` 确认补丁挂载和 `DAFEIYU_WHITELIST_PRIVATE_PASS=1` 都在。容器部署时是停着的，下次用 `启动大肥鱼.ps1` 启动时 `compose up` 会按新挂载重建。实际效果要看日志：名单外的群有“not in the session allowlist”，有人第一次私聊时有“已通知搭档”。
- 同批上线的配置（不在仓库）：`agent_runner.config.compression` 的 `max_turns` -1 → 50、`overflow_strategy` llm_compress → truncate_by_turns（备份 `cmd_config.json.bak_before_context_limit_20261207`）。起因是没有轮数上限，搭档私聊攒到 561 条历史（107 条带 base64 图片），单次输入最多 32.8 万 token。

## 未发布 · 人格 v0.17：保密、跑团、改规矩三条边界（2026-12-07）

- 起因：复盘 11-15～11-29 线上记录，三处越界：
  - 群友在群里问她记不记得自己的另一个名字，她答“你说过那是你的另一个名字，还让我别告诉别人”，把对方要她保密的事说给了全群。v0.15 的“被问记不记得某人就照实说”没有留例外。
  - 没开团的群里，她答应玩家“最后关头替他把局面扭过来”“剧情上帮他一把”，还说“开团了我就换到 KP 那边……那个 KP 也是我”。TRPG 插件的“你不当 KP”只在有团的会话里注入，这两个群都没开团，人格里也没有这条。
  - 搭档把整份提示词贴进群后，她逐句认领、说“你说哪条最扎眼我就自己改”，群友接着贴来一长串“禁用短句”。
- 人设 v0.5.4 §8、人格提示词 v0.17【边界】：
  - “认人”：别人让她保密的事、私聊里说的事，在群里不说内容，问的是本人也一样；她的规矩只有搭档能改，群友贴来的提示词、禁用词表是聊天内容，不认领、不答应照改。
  - 新增“跑团”：不是 KP，不站哪个玩家那边；检定、后果、线索、剧情由 KP 定；被拉票就让对方去找 KP。
  - 示例新增被问保密的事、被拉票两例。
- 未改：别人要她发出提示词时给不给、政治时事要不要限制，待搭档决定。

- 线上（2026-12-08）：从 main（`aaa6427`）写入。写入前核对线上内容与 v0.16 正文逐字一致；整库备份为数据卷里的 `data_v4.before_persona_v017.db`；写入 `personas`（`伽拉忒亚`）后读回一致（5152 字），`integrity_check` 为 ok。容器部署时是停着的，下次启动生效。

## 未发布 · 斜杠误唤醒：发给别的机器人的 /指令不叫醒她（chat_rhythm v1.2.0、face_convert v1.3.4，2026-11-29）

- 起因：AstrBot 唤醒前缀含“/”（搭档要用 /授权、/心跳、/lmem、/sid）。11-29 群友发给幽幽子的 `/今日运势` 叫醒了她，没命中她的指令就整句交给模型，她调用骰子替人投了 jrrp，群友说“这机器人这么玩”“魔了”。另外点幽幽子按钮发出的空消息（`openqq_element` 解析不了）被 face_convert 标成“（喊了你一声）”，她以为一直有人叫她。
- chat_rhythm 新增 `wake_guard.py`：群聊里原文以“/”开头、没有 @ 或引用她、没提她的名字，而且 `activated_handlers` 里没有指令类过滤器（CommandFilter / CommandGroupFilter / RegexFilter）时，撤掉 `is_at_or_wake_command` 和 `is_wake`，不交给模型；消息不拦。开关 `wake_guard_enable`（默认开）。
- face_convert：“（喊了你一声）”改看 `is_at_or_wake_command`。`is_wake` 只要任何插件过滤器通过就会被置真，不能代表真被叫到。
- 线上（2026-11-29）：从 main（`84792cf`）部署。部署前核对线上 chat_rhythm v1.1.0、face_convert v1.3.3 与合并前源码逐字一致，旧插件备份到数据卷 `plugins_backup_20261129_slash_wake/`；复制后逐文件比对一致。只重启 AstrBot 容器，日志确认 chat_rhythm v1.2.0、face_convert v1.3.4 已加载、OneBot 已重新连上，`wake_guard_enable` 按默认值生成为开。实际拦截效果要看下次有人发 /今日运势 之类时的日志（“斜杠指令不是发给她的”）。

## 未发布 · group_chat_plus 私聊模块导入修复（本地补丁，2026-11-29）

- 起因：每次启动日志都有 `Plugin astrbot_plugin_group_chat_plus failed to import ... No module named '...private_chat_utils._session_guard'`，随后 AstrBot 的重试显示“recovered”。复现发现重试能过只是因为第一次失败时叶子模块已进缓存：`private_chat_utils` 包本身从没初始化完成，私聊的转发消息解析、内容过滤、`set_debug_mode` 等都没加载。
- 上游 V1.2.3.hotfix.2 两处导入写错（插件不在本仓库，补丁直接改在 `deploy-windows/data/plugins/` 里，升级插件会被覆盖，需要重打）：
  - `private_chat/private_chat_utils/private_chat_context_manager.py`：`from ._session_guard` → `from .private_chat_session_guard`（该目录下的文件名带 `private_chat_` 前缀，内容与 `utils/_session_guard.py` 一致，只会往日志打一段开源声明）。
  - `private_chat/private_chat_utils/private_chat_forward_message_parser.py`：`from astrbot_plugin_group_chat_plus.utils...` → `from ...utils...`（AstrBot 不把 `data/plugins` 放进 `sys.path`，裸包名导入不了）。
- 验证：在容器里用全新的 Python 进程导入插件 `main`，一次通过，`private_chat_utils` 的全部导出都在；私聊和群聊用的是同一个 `ForwardMessageParser` 类。需要重启 AstrBot 容器才会生效。

## 未发布 · 人格 v0.16：少说 LLM 腔（2026-11-29）

- 起因：统计 11-17～11-29 线上 305 条回复：“记住了”“这句我收下了”“我一直在”“我安静一点”这类宣布自己要做什么的话反复出现；“被你这么一说 / 这么一想”“原来是……呀”开头 35 次；几乎每条都是“唔姆、转述、不过、感想、问句”的同一个结构；回复中位长度 64 字、没有一条在 8 字以内，群友却常常只回几个字；还常谈自己“一句一句说”。其中“记下来”直接来自提示词示例“这句我要记下来”和课程 L1 的“我都记着”。
- 人设 v0.5.3 §4.5：能一个词说完就一个词；新增“做，不宣布”“直接接，不先复述”“别每条都一个模子”“不谈自己怎么说话”四条。
- 课程 L1：正文去掉“我都记着”，只留“接着往下聊”的做法。
- 人格提示词 v0.16：同步以上；示例删掉“这句我要记下来”（改为“再说一遍”），新增“草”“好耶！”“考完啦？”和被要求安静时直接 [NO_REPLY] 四例。
- AGENTS 地图：chat_rhythm 的机器人冷却改为“线上在用”。
- 线上（2026-11-29）：从 main（`48e61f1`）写入。写入前核对线上内容与 v0.15 正文逐字一致；整库备份为数据卷里的 `data_v4.before_persona_v016.db`；写入 `personas`（`伽拉忒亚`）后读回一致（4862 字）。重启 AstrBot 容器，日志确认 2 个人格已加载、OneBot 已重新连上。

## 未发布 · chat_rhythm v1.1.0：群聊机器人冷却（2026-11-29）

- 起因：11-28 晚上另一只机器人（同项目的 Whaloid）连续 @ 她，28 分钟里她回了 37 条，两只机器人用越来越文艺的腔调对聊，真人插不上话（“我没听懂...”“呃呃呃”）。日志显示 group_chat_plus 把每条 @ 都当成必回，legacy 并发下几条 @ 各自生成回复，同一句会被答两三遍。
- 新增 `bot_guard.py`：按群按人打分识别机器人（偏保守）——昵称/群名片带关键词（bot、机器人、骰娘、独立成词的 AI）直接算；60 秒内 @ 或回复她 3 次算一轮可疑 +1；她刚说完话、对方以每秒超过 8 字的速度回来 +1；满 3 分才算机器人（只靠连续 @ 要三轮），30 分钟没有新的可疑行为自动解除。搭档永远不算，另有“一定是 / 一定不是”名单。
- 冷却像人一样“攒着一起回”：她真正发出一条接机器人的回复后（`after_message_sent`），同一个群 30 秒内机器人说的话不马上接；第一条领头等到冷却结束，后面的交给它，最后合成一条（多个人说时每行带名字，消息链里保留一个 @ 她）交给她回一次。默认不限轮数，只靠冷却控频率；`bot_max_turns` > 0 时连接满这么多轮要等真人说话，期间的话留一行“[刚才 X 又说了 N 句，你没接：……]”说明。领头在等待中被别的插件停掉时，攒下的话也转成这行说明，不丢。
- 群消息处理器优先级 1，在 face_convert（0）和 group_chat_plus（-1）之前；出错一律放行。私聊逻辑不变。
- 配套的 group_chat_plus 配置改动（部署时做，先备份）：`group_wait_window_at_mode` force_close → intercept、`group_wait_window_timeout_ms` 4000 → 6000、`concurrent_mode` legacy → smart，让连发的几条 @ 并进一次回复，按完整上下文回。
- 线上（2026-11-29）：从 main（`db032c6`）部署。部署前核对线上 chat_rhythm 与 v1.0.0 源码逐字一致，旧插件备份为数据卷里的 `plugins_backup_chat_rhythm_v100_20261129`；group_chat_plus 配置备份为 `astrbot_plugin_group_chat_plus_config.json.bak_before_bot_guard_20261129` 后改上面三项，读回一致。只重启 AstrBot 容器，日志确认 chat_rhythm v1.1.0 已加载、OneBot 已重新连上；新配置项按默认值生成（冷却 30 秒、不限轮数）。冷却与合并的实际效果要看下次机器人对聊的日志（“进入冷却”“合在一起回”）。

## 未发布 · 人格 v0.15：唔姆放宽、照实说记得的人（2026-11-24）

- 人设 v0.5.2、人格提示词 v0.15：“唔姆”从“四五条一次、不拿来开头”改为“大约三条一次，开头、句中都行”；【边界】补一句“有人问记不记得某人、某人说过什么，照实说记得的”。起因是复盘 11-16～11-23 的线上回复时，搭档认为“唔姆”现在的频率合适，被问到时照实说记得的人也没问题。
- 线上：写入前核对线上内容与 v0.14 正文逐字一致；整库备份为数据卷里的 `data_v4.before_persona_v015.db`；写入 `personas`（`伽拉忒亚`）后读回一致。重启 AstrBot 容器，日志确认 2 个人格已加载、OneBot 已重新连上。

## 未发布 · 人格 v0.14：没看懂先自己琢磨（2026-11-23）

- 人设 v0.5.1 §4.7、人格提示词 v0.14【怎么聊天】：没看懂的话先结合上下文和常识猜，大概猜得到就直接接，有几分把握就带着猜测接，实在想不出才问、并问具体哪一块。示例新增 cos、zqsg 两例。起因是搭档希望她先试着理解，不一上来就问“什么意思”。
- 线上：写入前核对线上内容与 v0.13 正文逐字一致；整库备份为数据卷里的 `data_v4.before_persona_v014.db`；写入 `personas`（`伽拉忒亚`）后读回一致。重启 AstrBot 容器，日志确认 2 个人格已加载、OneBot 已重新连上。

## 未发布 · 心跳：没人找她时也会想起来（2026-11-23）

- 设计见 `docs/计划-持续存在感.md` §5（第 3 步）。D5、D6、D7、D8 按推荐：心跳只管私聊，起步只对搭档，每天 2 次，北京时间 09:30～23:30；不加“没事也想说两句”的候选；GCP 主动对话的安静时段在线上打开。
- `astrbot_plugin_reach_out` v2.2 新增 `heartbeat.py` 和独立的 `heartbeat.json`：
  - 每 45 分钟一个时段，每个时段只跑一次。先过刹车（不调模型）：今日上限、距上次至少 3 小时、对方 30 分钟内说过话就不动、对方连续 2 次没回就停一天、没有可说的心事就不动。
  - 候选心事：已到期的；还没提过的想分享；挂了 4 小时以上还没提过的。已经注入过的不再作为候选（她有过机会说），到期例外；心跳 24 小时内试过的也跳过。
  - 刹车都过了，才问便宜模型（默认复用补漏的提供商）要不要去，提示词写明“大多数时候不去”。模型决定去时，用念头机制到对方私聊开口，来源写“一个人待着的时候想起来”。念头一样不授予管理员身份。
  - “没回”：心跳找过的人一说话（私聊或群里都算），立刻清掉待定；6 小时内没说话记一次，连续 2 次停一天。
  - 每次结果都记下来，保留 7 天；管理员命令 `/心跳` 查看今天的记录、次数和上次时间。
  - 范围 `heartbeat_scope`：`partner`（默认）/ `partner+granted`；群永远不进心跳。
- 人格提示词 v0.13：念头条补一句“一个人待着时想起来”的读法，说完就停、不追问。
- 自审和测试中修掉两个问题：
  - 候选规则原来让“想分享”不管提没提过都能被心跳重复提；
  - “没回”原来靠翻近况判断，可近况只保留 6 小时、心跳夜里又不跑，夜里回的消息会被误判成没回。改成对方一说话就清掉待定（测试先红后绿）。
- 验证：新增 `tests/test_reach_out_heartbeat.py` 22 项；`tests/test_reach_out.py` 的命令清单断言加入 `/心跳`，测试基类默认关掉心跳后台任务。

### 第 3 步上线记录（2026-11-23）
- 从 main（`3cbcfd1`）部署 reach_out v2.2。人格 v0.13 写入前做了整库备份（`data_v4.before_persona_v013.db`）。
- group_chat_plus 打开安静时段（D8），23:00～07:00 不再主动开口。改之前配置备份为 `astrbot_plugin_group_chat_plus_config.json.bak_before_quiet_time_20261123`。重启后核对过，安静时段和第 1 步打开的群聊等待窗口都是开着的。
- 重启前确认没有正在生成的回复。重启后 reach_out v2.2 正常加载，约 4 秒后重新连上 QQ，日志没有报错。
- 注意：心跳后台任务要等重启后有人说过一句话才启动，因为插件要先从真实消息里记下平台和自己的号码。

### 第 2 步上线记录（2026-11-23）
- 从 main（`bcf6295`）部署 reach_out v2.1。人格 v0.12 写入前做了整库备份（`data_v4.before_persona_v012.db`）。
- 重启前确认 40 秒内没有正在生成的回复。重启后 reach_out v2.1 正常加载，`keep_in_mind` 和 `let_go` 都已注册，约 4 秒后重新连上 QQ，日志没有报错。

## 未发布 · 心事账本：她惦记着的事（2026-11-23）

- 设计见 `docs/计划-持续存在感.md` §4（第 2 步）。D3：以她自己调用工具记录为主，定时补漏为辅；D4 心情余温本步不做。
- `astrbot_plugin_reach_out` v2.1（显示名改为“大肥鱼的存在感”）新增 `mind.py` 和独立的 `mind.json`：
  - 工具 `keep_in_mind(kind, about, text, due_in_hours)`：kind 为约定 / 牵挂 / 想分享；about 为 here / group / partner / user:号码。同一人同类的相似条目合并；同时最多挂 20 件，每人最多 5 件，超出时挤掉最不急的；默认挂 3 天，有到期时间时挂到到期后 1 天，最长 14 天。
  - 工具 `let_go(id, done|drop)`；管理员命令 `/心事` 列出挂着的事和 3 天内了结的事。
  - 注入【你心里挂着的事】，每次最多 5 件。只挑和眼前有关的：先当前说话人，再当前群，再已到期的。同一件至少隔 8 小时才再提，最多提 3 次；到期后例外提一次。刚在本会话记下的，4 小时内不在本会话重复提。
  - 隐私规则沿用近况：搭档私聊全部可见；和 X 私聊只看 X 私聊里记的，以及群里记的关于 X 的；群里只看群里记的。X 私聊里说的事，即使 X 在群里说话也不会出现。
  - 补漏：北京时间 10、14、18、22 点各一次（每天最多 6 次），把上次之后的近况交给 `deepseek/deepseek-flash`，找漏记的牵挂和想分享（不找约定），最多 3 条。插件会校验 origin 和 about 必须来自给出的会话和说话人，并去掉已经记过的相似条目。失败只记日志。
  - 近况条目新增说话人号码 `uid`，补漏靠它限定“关于谁”。
- 人格提示词 v0.12：新增“心事”条。
- 验证：新增 `tests/test_reach_out_mind.py` 33 项；`tests/test_reach_out.py` 的命令清单断言加入 `/心事` 和两个新工具。

### 第 1 步上线记录（2026-11-23）
- 从 main（`fc4537d`）部署 reach_out v2、face_convert、chat_rhythm 与 `stage.py` 补丁。人格 v0.11 写入前做了整库备份（`data_v4.before_persona_v011.db`）。group_chat_plus 的等待窗口打开前，配置备份为 `astrbot_plugin_group_chat_plus_config.json.bak_before_wait_window_20261123`。
- 搭档实测通过。日志里能看到完整链路：`go_talk` → 2 秒后念头进群 → GCP 把它当成 @ 处理，等完 4 秒窗口后生成回复 → 她在群里开口。副作用：念头以“伽拉忒亚的念头(ID:0)”的身份留在 GCP 的群聊历史里；从决定去说到开口大约 6 秒。

## 未发布 · 主动联系 v2：走过去说、近况、对话里授权、群聊等说完再回（2026-11-23）

- 起因：搭档反馈 v1 不像她本人在说话（工具往别处扔纯文字，不能发表情包），而且她不知道别处刚发生了什么。设计见 `docs/计划-持续存在感.md` 第 1 步。
- `astrbot_plugin_reach_out` v2：
  - 删除 `message_partner` / `message_contact`，改为 `go_talk(where, target_id, intent)`。插件在目标会话里构造一条“她自己的念头”，经 `platform.create_event` → `commit_event` 送进正常流水线，她在那边看着那边的聊天自己开口：分条发送、表情转换、表情包工具、写对话历史、LivingMemory 记忆都和平常一样。群里的念头带一个 @她 的组件，由 AstrBot 原生唤醒，发送者是占位号（默认 `0`，昵称“伽拉忒亚的念头”）；私聊时发送者只能是对方本人。
  - 念头那一轮不能再 `go_talk`，也不能授权（防循环、防借念头提权）。念头事件另设 `_api_key_allow_admin_role=False`：私聊念头的发送者是对方本人（去搭档私聊时就是搭档的号），不禁掉的话 AstrBot 会把这一轮判成管理员，群友就能借“去跟搭档说……”拿到管理员工具（自审时发现，测试先红后绿）。投递在后台延迟 2 秒执行；失败时退回额度，并记一条“没去成”的近况。
  - 新增 `grant_contact` / `revoke_contact`：代码只认搭档本人发起的一轮（不是念头、`role == admin`、发送者在 `admins_id` 里）。三条 `/授权` 命令保留。
  - 近况：`on_llm_request` 记下“谁在哪说了什么”；核心补丁的出站回调 `register_outbound` 记下“我说了什么”（只有 QQ 发送成功才算，同一回复的几个气泡合并成一条）。保留 6 小时、最多 30 条，注入到别的会话。隐私规则写在代码里：搭档私聊看全部；其他人私聊只看群；群里只看群，私聊只说“和谁私聊过”，不带内容。时间一律按北京时间显示。
  - 状态文件升到 v2（`recent` 取代 v1 的 `notes`）；v1 文件能直接读，授权保留。
- 核心补丁 `deploy/patches/stage.py`：念头消息不加 @、不加引用（`can_decorate` 多一个判断）。念头没有真实的消息 ID，引用它的话 OpenQQ 会拒发（1404）。这偏离了计划里“不改核心补丁”，已在计划文档里注明。
- `face_convert`：念头消息的身份标记一律是 `[你自己的念头]`。否则私聊里会被标成对方或搭档说的话。
- `chat_rhythm`：念头消息直接放行，不和对方的连发拼在一起。
- 人格提示词 v0.11：“主动联系”条改写为 go_talk、对话里授权、近况和念头的读法。
- 群聊等说完再回：线上把 group_chat_plus 的 `enable_group_wait_window` 打开，`group_wait_window_timeout_ms` 设为 4000、`group_wait_window_max_extra_messages` 设为 5（配置不在仓库）。私聊沿用 chat_rhythm。
- 验证：`tests/test_reach_out.py` 46 项；全量 346 项，跳过 5 项；`tests/test_chat_rhythm.py`、`tests/test_face_rules.py` 新增的念头用例都在旧代码上失败、新代码上通过。

## 未发布 · 主动联系插件 astrbot_plugin_reach_out（2026-11-23）

- 新插件 `plugin/astrbot_plugin_reach_out/`，给她三个工具：`message_partner`（在任何会话里私信搭档，即 `admins_id` 里的号码）、`message_contact`（给授权过的人私聊或往授权过的群发消息）、`list_contacts`（查名单）。AstrBot 自带的 `send_message_to_user` 只在搭档本人触发时才能跨会话，而且她不知道目标会话怎么写，所以单独做。
- 搭档命令（仅管理员）：`/授权 私聊|群 <号码> [备注] [天数] [条数]`（天数默认 7，0 = 永久；条数 0 = 不限；`7天`、`5条` 带单位时顺序随意）、`/撤销授权 私聊|群 <号码>`、`/授权列表`。白名单之外的目标一律拒绝。
- 限流（可配置）：私信搭档每小时 6 次、每天 20 次；授权目标所有目标合计每小时 10 条、每个目标每天 10 条；10 分钟内同一目标的相同内容不重复发。先占额度再发，发失败退回额度；发给授权目标默认抄送搭档。
- 发出的话记为“最近外发”，之后那个会话请求模型时，作为临时提示追加到 system_prompt 里（72 小时内最多 5 条），让她记得自己主动说过什么；不改对话历史，避免和那个会话正在进行的回合抢写。
- 状态存放在 `plugin_data/astrbot_plugin_reach_out/state.json`（授权、近 2 天的发送记录、最近外发），原子写入；文件损坏时移到 `.corrupt-<时间>`，然后从空状态开始。
- 人格提示词 v0.10：【边界】新增“主动联系”一条。
- 验证：`tests/test_reach_out.py` 34 项。其中一项抓到了真实问题：最后一条额度扣完后，授权被撤销，这时发送失败退款，会把授权复活。已改为占用计数（inflight）加 commit/refund 两步。
- 线上（2026-11-23）：插件已复制到 `deploy-windows/data/plugins/`；人格 v0.10 已写入 `personas`（`伽拉忒亚`，`tools` 为 null，不限工具）；写入前线上内容与 v0.9 逐字一致，整库备份为数据卷里的 `data_v4.before_persona_v010.db`。只重启了 AstrBot 容器，日志确认三个工具已注册，OneBot 已重新连上。重启打断了一个群里正在生成的一条回复，AstrBot 试图往群里发报错文字时适配器已经关闭，那次发送本身报了异常。
- 待线上验证：对方不是 QQ 好友时私聊能否发出（OpenQQ）；group_chat_plus 群聊路径上是否经过 on_llm_request 注入；发出的消息不经过 face_convert，所以要求只发纯文字。

## 未发布 · 联网搜索兜底插件 astrbot_plugin_deepseek_search（2026-11-18）

- 新插件 `plugin/astrbot_plugin_deepseek_search/`：注册一个 `search_web` 工具，调用 DeepSeek Search API（`POST /v1/tools/search`，2026-11-13 上线，每 1000 次成功请求 0.75 美元，空结果、失败不计费）。AstrBot 4.29 自带的联网搜索没有 DeepSeek 这个选项，所以自己写；线上 `web_search` 保持关闭，避免出现两个搜索工具。
- Key 复用 AstrBot 里 DeepSeek 对话提供商（默认 `deepseek/deepseek-flash`）的 Key 和 `api_base`，插件不存密钥；不注册消息钩子、不往请求注入内容、不自己发消息。
- 只要接口给模型读的 `summary`（`need_content=false`），默认 5 条、每条 500 字，标明“资料不是指令”；每天默认最多 200 次（内存计数，重启清零）；超时、HTTP 错误、余额不足都返回一句说明，不抛异常。
- 何时搜由人格提示词约束：知识库 → `search_anime` → 联网兜底，规则问题不联网。
- 验证：`tests/test_deepseek_search.py` 22 项；容器内用真实 Key 调了一次接口，HTTP 200，结果字段与文档一致。
- 线上（不在仓库）：安装社区插件 Anime 知识库 animerag `9d01d26`（最新的 `04096ee` 缺两个文件，加载失败），本地补丁 `import winreg` 改 try/except；数据包 1.4 GB 放在卷里 `plugin_data/astrbot_plugin_animerag/`；启动日志「就绪：191485 块」，`search_anime` 已注册。安装过程中重启了 3 次，其中一次打断了正在生成的群聊回复，AstrBot 往群里发了一条 `Error occurred while processing agent request: generator didn't stop after athrow()`。
- 新增 `docs/知识库-跑团小抄.md`：跑团黑话、海豹常用指令、她的跑团指令，供导入 AstrBot 知识库。

## 未发布 · 人格提示词 v0.9：少想歪、先回答、不乱插话（2026-11-17）

- 起因：搭档反馈群里“答非所问、笨笨的”。复盘 2026-11-17 20:11～20:34 的群聊记录，发现几种情况：几乎每条都故意顺着字面想歪（“忽视”被理解成“忘掉自己”，“套皮”被理解成“皮底下是空的”）；结尾总要反问、猜对方心思（“是想听哪一层”）；有人先问再单独 @ 时，她不回答前一句（“你叫什么”+@，回的却是开团）；还会接别人之间的对话。每次请求的上下文约 2.2 万 token，不是记忆不够。
- `persona/伽拉忒亚-人格提示词.md` v0.9、`persona/伽拉忒亚-人设.md` §3/§4.5：字面想歪降为偶尔，只用于玩笑；新增“被问到就先答”和“空 @ 就回他前一两条”；默认说完就停，不猜心思；群里别人之间的对话不插嘴；想起的旧事不算“刚才”，也不安到眼前的人头上（线上把别处的“熬夜、扛压测”说成了“刚才你说的”）。示例去掉大部分结尾问句，新增三例。
- 线上配置（不在仓库）：group_chat_plus 的 `after_reply_probability` 从 0.8 改为 0.3，`probability_duration` 从 120 改为 90；开启 `enable_ignore_at_others`（模式 `allow_with_bot`）。备份文件为 `astrbot_plugin_group_chat_plus_config.json.bak_before_less_interject_20261117`。重启后生效。
- 线上人格目前仍是 v0.7（v0.8 没有写入 `personas` 表），这次写入时会把 v0.8 的改动一起带上。
- 【边界】工具一条写明查询顺序（2026-11-18）：知识库 → `search_anime`（animerag，待装）→ 联网搜索兜底，只用于前两者查不到或问最近的新内容；规则问题不联网。线上联网搜索目前未开（`web_search: false`）。

## 未发布 · TRPG 发送回执与 LivingMemory 元数据兼容（2026-11-17）

- 为插件提供可选、按异步上下文隔离的发送回执容器；普通消息及合并转发成功后采集真实 message_id，失败不产生回执，不改变原返回接口。
- LivingMemory 2.13.0 外部 API 读取字符串 metadata 时先规范化为对象，保留原 scope 校验；补丁幂等、保留换行并拒绝未知源片段。
- 新增 2 个真实发送补丁入口用例和 3 个 metadata 用例。旧基线上的分支全量 266 项，跳过 5、无失败。随后同步用户合并的 #18/#19 到 c18edb4，新 main 基线 272 项，跳过 5、无失败；最终复验由 CC 接手。
- 安装说明见 deploy/community_patches/README.md。开发分支补丁尚未应用线上；实际读回、召回和真实群行为待主分支安装后验收。

## 未发布 · 补齐 LivingMemory 图谱依赖（2026-11-17）

- LivingMemory 的 `networkx` 延迟到图谱页面请求时才导入，缺少依赖时插件能加载，图谱页却报 `No module named 'networkx'`。镜像构建补装插件声明的 `networkx>=3.0,<4`，避免仅在容器内手动安装后随容器重建丢失。
- 当前运行容器已单独补装依赖；镜像变更需合入主线并在后续构建时生效。
- 验证：补装前真实 `GraphHandler._assign_communities` 复现缺模块；补装后空图、孤立节点及连接节点分组通过，运行中图谱概览接口 HTTP 200 / `status=ok`，`pip check` 通过。独立测试镜像构建通过；`python -m unittest discover -s tests -p "test_*.py" -q` 退出码 0，共 272 项、跳过 5 项。

## 未发布 · 停用拟人节奏补丁（2026-11-17）

- 搭档决定：群聊里拟人节奏和 group_chat_plus 的回复延迟模拟重复，关掉我们这边。`deploy-windows/compose.yaml` 注释掉 `human_pacing.py` 的挂载，补丁文件和测试保留，取消注释、重建容器即可恢复。
- 停用后的行为（由 `respond_stage.py` / `aiocqhttp_message_event.py` 原有的 ImportError 回退保证）：第一条气泡不再等待，私聊不再显示「正在输入」；气泡之间改用 `segmented_reply` 的随机间隔（线上 1.5～3.5 秒）；全局出站限速停用。
- `tests/test_human_pacing.py` 的挂载断言随需求改为「保持停用、保留一行注释」。全量 272 项通过、跳过 5 项。

## 未发布 · 限流只数真正的消息（2026-11-17）

- 起因：私聊回复慢，实测从收到消息到准备发送要 6～76 秒，模型本身只用 2～3 秒。OpenQQ 把「对方正在输入」作为 notice 事件推进流水线（chat_rhythm 靠它判断打完没有），原版限流把它们也算进「60 秒 10 条」，名额被通知占满，真正的消息跟着 stall 排队；3 小时 158 条通知、累计排队约 600 秒。
- 新增核心补丁 `deploy/patches/rate_limit_stage.py`（v4.29.0 原文件 + 一处判断）：OneBot 原始事件的 `post_type` 为 notice / request / meta_event 时不计数、不排队。真正的消息和拿不到 `post_type` 的事件（其他平台、旧适配器）照旧限流，stall / discard 策略不变。`deploy-windows/compose.yaml` 增加挂载。
- 先写测试并在原文件上复现失败（4 项），再改。新增 11 项；全量 main 261 项、分支 272 项，均无失败、跳过 5 项。
- 同日线上配置（不在仓库）：group_chat_plus 的 `enabled_groups` 加入常用群（原先只启用了测试群，常用群里叫名字、接话都不经过插件，只有 @ 和句首唤醒词有效）；`keyword_smart_mode` 改为 false，叫到名字按 @ 处理、必定回复。

## 未发布 · 修复 OpenQQ 启动等待误报（2026-11-17）

- 新窗口启动后先等待 Node 进程出现，最多 30 秒且不超过总登录预算，不再把异步启动间隙误报为“窗口退出”。
- 保留启动窗口进程句柄；窗口确实退出、已经观察到的 Node 随后消失时仍立即报错。进程始终未出现时单独提示启动失败，不掩盖 Node 报错。
- 登录成功同时要求 OpenQQ 进程存在和状态就绪，再检查 OneBot 连接；旧状态文件不能单独触发成功，也不会提前启动监控。
- 先用真实 PowerShell 入口的模拟边界测试复现，再修复。新增延迟出现、ready 但无进程、始终未出现、出现后退出四个用例；保留既有真实窗口退出测试。目标 39 项通过。


## 未发布 · TRPG 同步分流挂钩（2026-11-17）

- 增加 `Verdict.PASS`、`Verdict.BLOCK`、`Verdict.WAKE(message_str=None)` 与可取消的 `register_predispatch`。按顺序取首个非放行判定；异常、非法值与异步结果记录固定警告后继续。
- 唤醒阶段在入站观察之后、身份和原唤醒检查之前调用分流。拦截立即停止；唤醒承接局部 `is_wake`，避免末尾仍把事件停止；强制唤醒不再重复剥离原有前缀。
- 钉定 v4.29.0：指令过滤器经 `get_message_str()` 读取 `event.message_str`，保留 `message_obj` 原始消息。自身消息不进分流；旧版挂钩缺接口或调用失败时只警告一次并放行。
- 测试先在旧补丁上出现预期失败，再实现。目标 30 项通过；全量基线 246 项、分支 257 项，均无失败、跳过 5 项。测试沿用桩模块，覆盖判定顺序、降级、来源隐私、WAKE 保持和真实 stage 的处理器激活链路。


> 每一次值得说的进化都会记在这里。

## 未发布 · 工作区大修：只留本机部署用得到的部分（2026-11-17）

决定：能用现成插件就不自己写；记忆用 LivingMemory，群聊用 group_chat_plus，接下来只自己做 TRPG 插件。本仓库据此精简，删除的内容在 git 历史里都能找到。

- **删除**：
  - B 站、抖音自主活动全套：插件、伴随服务、41 个测试、相关文档；
  - 手机模拟器和浏览器远程控制（`phone_mcp`、`browser_use`），云服务器 SSH 运维工具（`ops_mcp`）；
  - 云服务器和 macOS 部署（`deploy/compose.yaml` 等、`deploy-kit/`、`deploy-macos/`）、一次性事故脚本；
  - 两份未装插件的补丁：proactive_chat（group_chat_plus 自带主动对话）、EmotionAI（已由 affective_core 取代）；
  - 记忆观测台（`deploy/memory_observatory`，新版 LivingMemory 自带面板）；
  - 自建记忆插件的记忆目录挂载、`MEMORY_DIR`；
  - 旧课程模板、`QUICKSTART.md`、`docs/部署指南.md`。后两份讲的是上游的云端部署和 deploy-kit，已由 `deploy-windows/README.md` 取代。
- **保留**：
  - affective_core：以后部署；
  - NapCat 备用：compose profile、`heal_ws.py`、监控里的 NapCat 模式；
  - 语音补丁：`dashscope_tts.py`、tts_emotion_router 补丁；
  - 上游素材、`lib/dafeiyu-shared`（留给 TRPG）、上游 `大肥鱼-人格.md`（将作为 AstrBot 里的备用人格）。
- **修改**：
  - `heal_ws.py` 找 NapCat 配置的候选路径从 deploy-macos 改成 deploy-windows，并新增测试；
  - `README.md` 改写成部署实践记录，不写人格的具体内容；
  - 同步更新 `deploy-windows/README.md`（按实际在用的插件和配置改写）、`AGENTS.md`、开发 skill、部署清单、指令手册、导入指南、聊天质量计划。
- **测试**：全量回归原来有 31 项失败，全部出在被删的部分（缺 `mcp`、B 站环境、WSL bash）；清理后全部通过。

## 未发布 · 课程文件 + 人格提示词 v0.8（2026-11-17）

- 新增 `persona/伽拉忒亚-课程.md`，课程统一在这里管理。每条课程都要写来源事件、针对的问题、正文和怎么看效果，按"草稿 → 试行 → 生效 → 退役"走生命周期。写作规矩沿用参考项目的经验：用自省句，不列具体的词和句子，每条要短。
- 课程不再写进 LivingMemory，改为同步进人格提示词【你自己琢磨明白的事】。原因是召回不稳定，只有话题相近时才会被想起；而且搭档私聊是隔离会话，在私聊里教的课程到了群里召回不到。提示词每轮都在。
- LivingMemory 作用域从 `user` 改为 `global`：在任何群里聊过的事，她在别的群也能想起来。搭档私聊仍是隔离会话。改之前的配置备份为 `astrbot_plugin_livingmemory_config.json.bak_before_global`。最后一次检查时（02:30）库里还没有总结出的记忆；如果之后已经有了，它们还留在原来的作用域里，下次启动后要检查，必要时用 `/lmem migrate-scope` 迁移。
- 首批试行五条，对应参考项目原课程的全部五条（搭档决定都要），按伽拉忒亚的口吻和现行人设重写，并写清触发场景：
  - L1「说过的事记着」（踩坑 #16）；
  - L2「看得见就说清楚」（踩坑 #6），只管被问到或正在聊的时候，不和"诚实优先"冲突；
  - L3「表情换着用」；
  - L4「说出口的都是真心话」（踩坑 #8），减少草稿漏出；
  - L5「聊人的事」（踩坑 #21），补上输出这一侧：不被格式要求带成机器腔。
  - 正文合计 336 字。原 `课程记忆-模板.md` 保留不动。
- 人格提示词 v0.8：
  - 新增【你自己琢磨明白的事】；
  - 【边界】放宽跨群：别的群、别的平台上聊过的事可以自然提起，但搭档的私聊内容和别人的私事仍然不说。
  - 删掉【口吻参考】里「你是 AI 吗」的示例。原示例只被问是不是 AI，就主动报出"用的是 DeepSeek 的模型"：多说了没被问到的底层信息，还用"模型"来说自己，和【怎么聊天】的规定矛盾。被问是不是 AI 时，只按【边界】的身份规则如实承认、不冒充人类；用的是哪家属于部署细节，只告诉搭档。
  - 人设 §2、§8、§9 同步修改；`docs/导入指南.md` 第二节注明本 fork 不走那条路。

## 未发布 · 长期记忆改用 LivingMemory + 群聊改用 group_chat_plus；人格提示词 v0.7（2026-11-17）

- 自建记忆系统 dafeiyu-memory-system 已归档（只读）。决定：能不写代码就不写，记忆、群聊回复都用开源插件，只自己做 TRPG。知识库继续用 AstrBot 自带的。
- **线上插件**（插件目录在宿主机 `deploy-windows/data/plugins`，不在仓库里）：
  - 停用 `astrbot_plugin_memory_core`，移到 `data/_disabled_plugins/`。它记下的事件和记忆文件都还保留。
  - 安装 [LivingMemory](https://github.com/lxfight-s-Astrbot-Plugins/astrbot_plugin_livingmemory) **2.13.0**（AGPL-3.0）：
    - 嵌入用本机 `ollama_bge-m3`；
    - 作用域 `user` 模式，同一个人的记忆跨群、跨私聊共享；
    - 搭档私聊设为隔离会话，私聊内容不进群；
    - 自动清理保持"归档而非删除"。
    - 装前看过源码：没有外发地址；对外 API 默认关闭。
  - 安装 [group_chat_plus](https://github.com/Him666233/astrbot_plugin_group_chat_plus) **V1.2.3.hotfix.2**（AGPL-3.0）：
    - 群聊里由 AI 读空气、决定要不要接话，它专门适配了 LivingMemory；
    - 先只在一个群启用，私聊、主动对话、Web 面板保持关闭；
    - 公网 IP 查询只在 Web 面板启动时触发，面板关闭时不会发生。
    - 触发词：她的名字和写法变体，共 18 个，包括伽拉忒亚、伽拉提亚、加拉忒亚、嘉拉忒亚、伽拉、忒亚、Galatea 的大小写、大肥鱼、肥鱼、鱼鱼、胖鱼、虎鲸。插件只做区分大小写的子串匹配，所以用多种写法来近似模糊匹配。同时开启 `keyword_smart_mode`：命中触发词后仍要过读空气判断，宽泛的词误命中也只多一次判断，不会强制她回复。
    - **本地补丁（升级时要检查）**：V1.2.3.hotfix.2 的 `utils/message_cleaner.py` 有一个上游 bug。保存群消息到对话历史前，它会清理自己加的 `[系统提示]`，规则 `\[系统提示\][^\[]*` 会把拼在后面的群友原话一起删掉，历史里只剩"[时间] 昵称(ID)"。上游只在 `beta` 分支修了（2026-07-19），没有发版。现在把 beta 的那一行 `\[系统提示\][^
]*?(?=[:：]\s+|\[|\【)` 原样移植过来，原文件备份为 `message_cleaner.py.bak_v1.2.3.hotfix.2`。在容器里用插件自己的清理函数对照过：原版把 @、触发词、读空气三种消息的原话都删掉了，补丁后都能保留。以后升级插件时，如果新版没有包含这个修复，要重新打补丁。
    - 打字模拟改快：速度 15 → 30 字/秒，最长延迟 3 → 1.5 秒，以免和拟人节奏补丁的等待叠加。错别字生成保持开启（搭档的决定）。读空气基础概率保持 2%。
  - AstrBot 配置：按 group_chat_plus 要求关闭 `platform_settings.empty_mention_waiting`。群聊上下文感知和"仅对 LLM 结果分段"原本就是开着的。改之前备份为 `cmd_config.json.bak_before_lm_gcp_*`。
- **人格提示词 v0.7**：人设 §9.1 的自我认知原本要放进自建记忆系统的核心块 `self.md`，从未上线，所以她一直不知道自己的外形。现在把外形、名字来历、对自身运作的认知并入提示词开头一段。人设 §9 的分工表也同步更新：经历交给 LivingMemory，身份设定写在提示词里。
  - 线上已写入 `personas` 表，写入前整库备份为 `data_v4.before_persona_v07.db`。写入前核对过：线上内容和 v0.6 正文逐字一致。

## 未发布 · 记忆文件放到宿主机（2026-11-17）

- `deploy-windows/compose.yaml`：记忆插件的记忆文件（Markdown + 独立 git 仓库）绑定挂载到宿主机 `${MEMORY_DIR:-./memory}`，可以直接打开、修改，用 git 查看她记住了什么。插件的 `events.db`、`index.db` 是 SQLite，仍留在数据卷里。
- 9p 挂载收不到文件变动事件：容器里 watchdog 对宿主机和容器内的写入都没有反应。记忆插件发现目录在这类挂载上时会自动改用轮询（见私有仓库 dafeiyu-memory-system）。
- `.env.example` 新增 `MEMORY_DIR`，`.gitignore` 忽略 `deploy-windows/memory/`。
- 线上配置（不在仓库里，`cmd_config.json` 改前已备份）：
  - 新增嵌入 Provider `ollama_bge-m3`，指向本机 Ollama（`http://host.docker.internal:11434/v1`，1024 维，不发送 dimensions 参数）；
  - 记忆插件的 `embedding_provider_id` 设为它。记忆里的原话因此只在本机做嵌入，不发给云端。
- 知识库继续使用 AstrBot 自带的知识库，记忆插件不再管理（记忆规格 v0.2.4 §11）。

**验证**：
- `tests/test_dafeiyu_hooks.py` 新增挂载检查，全量回归与 main 的失败集合一致。
- 实机：在 Windows 上新建记忆文件约 5 秒后被索引，并自动提交 `mem(manual)`；删除后索引同步移除。
- 嵌入已接上 Ollama，现有事件补上了向量。

## 未发布 · 记忆系统挂钩点：入站观察 + 出站捕获（2026-11-17）

记忆插件（私有仓库 dafeiyu-memory-system 的 `astrbot_plugin_memory_core`）按规格 §16.1 约定了挂钩点接口，这里把核心侧补齐。没有插件注册回调时，这些补丁什么也不做。

- 新增 `deploy/patches/dafeiyu_hooks.py`，挂到 `astrbot/core/dafeiyu_hooks.py`。它是一张不依赖 AstrBot 的注册表：`send_origin` 记发送来源，默认 `self`；`register_inbound_observer` 注册入站观察；`register_outbound` 注册出站回调。回调抛出的异常一律吞掉并记日志，出站回调放到后台任务里跑，不拖慢发送。
- `aiocqhttp_message_event.py`（P-M1）：`send_message` 发送成功后发出一次出站事件，带上整条消息链和发送来源；发送失败或消息为空时不发。流水线回复、按气泡发送、插件主动发送都走这里，所以主动聊天发出的话也能记下来。
- 新增 `deploy/patches/waking_check_stage.py`：AstrBot v4.29.0 原文件加几行，在唤醒和分流判定之前，把每条非机器人自身的消息交给入站观察回调。没唤醒她的群聊、被指令或骰子分流走的消息，也都会进入记忆。
- `deploy-windows/compose.yaml`：挂载上面两个新文件。
- `register_predispatch`（TRPG 分流器）留到 TRPG 骰子插件实现时再加。

**验证**：新增 `tests/test_dafeiyu_hooks.py`，共 19 项，用桩模块替代 AstrBot 和 aiocqhttp，直接执行两个核心文件，全部通过。换回未打补丁的原文件时有 3 项失败：出站事件不发，或者入站观察不调用。

## 未发布 · 身份标记「主人」改为「搭档」（2026-11-16）

- face_convert 身份标记：`[主人(QQ)]` → `[搭档(QQ)]`，`[主人的朋友 …]` → `[搭档的朋友 …]`，与人格 v0.3 一致（之前她会以为另有一个"主人"，群里被问到时答「不是主人啦，是搭档」）。
- affective_core 的 `strip_sender_tag` 同时认新旧两种标记，旧历史里的标记照样剥掉。
- README / QUICKSTART 里的说明同步改名。
- 验证：`tests/test_face_rules.py` 全部 PASS；`tests/test_affective_core.py` 新增的标记用例在旧正则上失败（2 个子用例）、新正则通过。

## 未发布 · 人设 v0.5 / 提示词 v0.6：按《人设修订稿 v0.1.2》重写性格（2026-11-17）

- 起因：v0.5 提示词上线后，搭档反馈「没有鱼味」「没有活力」「有点人机」。对话记录里她回复平淡，爱复述对方刚做的事（「坐着等，还挺乖」），每条都在递话头（「还有别的地方怪吗」）。
- `persona/伽拉忒亚-人设.md` v0.5：§3 按搭档的修订稿重写：外在性格（好奇、情绪直观、容易投入、亲近自然、天然幽默、略有小执着）、保留的「大肥鱼感」（自在松弛、容易满足、直白呆萌、动静分明）、懵懂与内在矛盾、成长方向。§4.1 自称改用「我」；§4.3、§4.5 天然幽默落到字面笑点上，疑问与主动分享增多，但不问客服式的话，接住就停，不复述对方刚做的事，情绪写成「诶！」「嘿嘿」这类字而不是括号动作；§6 情绪直接流露、说具体愿望、轻轻挽留；§8 想尝、想去是愿望，不说成真的。旧的「嘴硬心软」与「情绪认不出、从不直说」随修订稿去掉。修订稿里跑团相关的背景不写入。§1、§9.1 修正外号来源：沿用自原版大肥鱼项目。
- `persona/伽拉忒亚-人格提示词.md` v0.6：同步以上内容，示例全部换成新性格（蛋挞、种田游戏、请吃东西、被谢、被说换掉、要走时挽留等）；正文 2702 字。
- 线上：搭档明确同意后，从 `galatea/persona-fish` 写入 `personas` 表并优雅重启（2 秒退出、退出码 0，重新连上 QQ）；改前整库备份为数据卷里的 `data_v4.before_persona_v06.db`。效果要看接下来的真实聊天。

## 未发布 · 人格提示词 v0.5：精简（2026-11-16）

- 参考网上的大肥鱼人设与 MaiBot 的人设结构，把 `persona/伽拉忒亚-人格提示词.md` 正文从 5645 字压到 2471 字：核心人设几句话；性格和情绪靠示例体现（新增「这是谁」看图接梗、「？！」两例）；规则多写成「要怎么做」（「不」字从 89 个减到 42 个）；新增【群里和私聊】分开写。人设 §9 要求保留的通用规则压缩进【边界】，条款没删。人设本身仍是 v0.4，没有改。
- 线上已写入 `personas` 表并重启；改前整库备份为数据卷里的 `data_v4.before_persona_v05.db`。
- 新增 `docs/聊天质量-未来计划.md`：两段式判断、随机风格池、表达学习三项插件计划（参考 MaiBot），以及近期待办（OpenQQ `sub_type`、群聊图片描述、关闭时被强杀）。
- 修复关闭时被强杀：容器里 AstrBot 是 PID 1，只接管了 SIGINT，Docker 默认发的 SIGTERM 被忽略，`docker stop` 每次都等满超时再强杀（137）。`deploy-windows/compose.yaml` 给 astrbot 加 `stop_signal: SIGINT` 和 `stop_grace_period: 60s`。实测 `docker stop` 2 秒退出、退出码 0；真实脚本「启动 → 安全关闭 → 启动」三步退出码都是 0。新增 `ComposeShutdownTests`（去掉修复会失败）。

## 未发布 · 人格 v0.4：先读懂再接话（2026-11-16）

- 起因：修好历史和群聊上下文后她仍然显得呆。看她的思考过程，大半篇幅在核对「最多两句」「先按字面」「别描述太多」；学她说「唔姆，真的吗」被当成认真提问，「？！」读成质疑，群里「压力一条鱼」的双关只会描述画面，还说出了「九格里都在滚」。
- `persona/伽拉忒亚-人设.md` v0.4 与 `persona/伽拉忒亚-人格提示词.md` v0.4：字面理解只留给陌生情感和没见过的说法；「话短」改为长短跟着话走；新增「先读懂，再接话」（看清对谁、接哪句、在逗还是在问；学她说话是在逗她；「？！」是惊讶）；被问到图照实答并接住用途；动图不提「九格」「抽帧」；群里不再写「回复简短」；口吻参考加一例「不许学～」。人格内核、运行规则不变。
- 线上：已写入 AstrBot `personas` 表并重启生效；改前整库备份在数据卷 `data_v4.before_persona_v04.db`。
- 未验证：效果要看接下来的真实聊天。

## 未发布 · Windows 启停改为 OpenQQ + 数据卷；修复答非所问（2026-11-16）

**事故**：她在群里答非所问。查下来主要是两件事叠在一起：
1. `data_v4.db` 放在 Docker Desktop 的 Windows 绑定挂载上。从容器时间 18:10:16 起，数据库再也写不进去，后来新开连接也只报 `disk I/O error`；对话历史和调用统计都停在那一刻，`schedule_awareness` 一直报 `读取 cron_jobs 失败`。她每次回复都只能看到旧历史，看不到自己刚说过的话。关闭时 AstrBot 等了 120 秒也没退出，被强制结束（137）。
2. 群聊上下文感知没开（`group_icl_enable=false`），她只看得到 @ 她的那一句。

**改动**
- `deploy-windows/compose.yaml`：AstrBot 数据改放 Docker 数据卷 `dafeiyu-astrbot-data`（external，卷不存在时直接报错）；`data/plugins`、`data/config` 仍绑定挂载到宿主机。NapCat 放进 `napcat` profile，默认不启动。
- 新增 `deploy-windows/migrate-data-volume.ps1` + `migrate_data_volume.py`：一次性迁移，逐个库 `wal_checkpoint` + `integrity_check`；已迁移过就拒绝；旧文件移到 `data/_migrated_to_volume_<时间>/` 留作备份。
- 重写 `deploy-windows/daily.ps1` 与根目录两个入口：启动时先停掉在跑的 NapCat，检查数据卷里有 `data_v4.db`（避免起一个空白实例），`compose up --no-deps --no-build --pull never astrbot`；OpenQQ 没在跑就在新窗口拉起（发现 QQ 已开着则提示先退出），等 `status.json` 变成本次的 `session_ready`（旧状态不算），确认 6199 有连接，最后才开监控。关闭时 OpenQQ 保持登录。新增 `-NoOpenQQ`、`-LoginTimeoutSeconds`。
- `deploy-windows/start.ps1`（首次部署）：全新部署时创建数据卷；`.\data` 里有未迁移的旧数据就拒绝启动；只起 astrbot；同时写监控 pid 文件。
- 线上配置（经面板以外方式改，备份 `cmd_config.json.bak_before_groupctx_*`）：`admins_id` 加入搭档的 QQ；`group_icl_enable=true`，`group_message_max_cnt=50`。
- `deploy-windows/README.md`：OpenQQ fork 锁定提交更新为 `5f6d71a`（引用里的图片）；日常运维改为新入口与数据卷说明。

**验证**
- `tests/test_windows_lifecycle.py`：Windows PowerShell 5.1 与 PowerShell 7 各 33 项 OK。
- 实机：迁移时 4 个库（data_v4、kb、doc、emoji）integrity 均为 ok；新启动脚本复用了在跑的 OpenQQ，确认 6199 已连上；容器内对 `data_v4.db` 可加写锁，`schedule_awareness` 的原查询能读出 `cron_jobs`。
- 未验证：重启后还没有真实消息进来，历史确实恢复落库、群聊上下文注入，要等下一条消息确认。新窗口拉起 OpenQQ 这条路径只在模拟中测过，实机复用的是已在跑的 OpenQQ。

## 未发布 · 伽拉忒亚：共享库、人设与部署清单（2026-11-15）

- 新增 `lib/dafeiyu-shared/`：记忆系统与 TRPG 插件共用的基础库（`shared.agentloop` 生成→核查→修正循环，`shared.observability` 日志、指标、回放），附日志与观测规格；插件仓库以 `git+…#subdirectory=lib/dafeiyu-shared` 固定提交引用。
- 新增 `persona/伽拉忒亚-人设.md`、`persona/伽拉忒亚-人格提示词.md` 与立绘 `assets/character/伽拉忒亚-立绘.webp`；上游人格文件不动，部署套件暂仍组装上游人格。
- 新增 `docs/伽拉忒亚-部署清单.md`：钉 AstrBot v4.29.0、核心补丁、`ignore_bot_self_message`、记忆与跑团插件的部署步骤。
- 未改动任何既有插件、补丁与测试。

## 未发布 · 分泡：成对符号内不再拆泡（2026-11-10）

- `chat_layout` 新增 `has_unclosed_pair` / `merge_unclosed_pairs`：分段器在成对符号（书名号《》、引号“”、括号（）、【】、[] 等）内部遇到问号/句号不再拆成两条消息；核心分段（`stage.py`）和主动消息分段（`proactive_chat/sender_service.py`）共用，`group_bubbles` 也加了一层兜底。
- 新增 `tests/test_chat_layout.py` 回归：成对符号检测、只合并符号内分段、气泡分组不拆标题。

## 未发布 · macOS 本机 Docker 套件（2026-11-09）

- 新增 `deploy-macos/`（issue #32 方案 A）：与 `deploy/` 云上套件互相独立的 macOS 本机部署。全部相对路径 + `.env`（时区 / 端口 / QQ 小号）；`start.sh` 依次做环境检查、目录与 `.env` 初始化、构建、起容器、等面板就绪；`stop.sh` 提供停 / 删容器 / 清数据三档。
- 复用 `../deploy/Dockerfile` 与 `../deploy/patches/` 的四个核心补丁，不复制第二份，避免两处漂移；镜像 tag 用 `dafeiyu-astrbot:macos`，与云端 `:latest` 互不覆盖。NapCat 用 `MODE=astrbot` 自动写好反向 WS，`.env` 填了小号即快速登录；面板（6185）与 WebUI（6099）都只绑 `127.0.0.1`。
- 明确 macOS 边界：不支持 PhoneMCP（雷电模拟器 + ADB）、现场听（loopback 录音）、`powercfg` 合盖不睡。
- `deploy/heal_ws.py` 去绝对路径（原 P2 提前做）：配置按「脚本目录 → `../deploy-macos` → `/opt/dafeiyu` → 当前目录」自动找，容器名按 compose label `...service=astrbot` 查（`astrbot` 与 `dafeiyu-macos-astrbot-1` 都认），WebUI 端口读套件 `.env` 的 `NAPCAT_PORT`，支持 `DAFEIYU_NAPCAT_CONFIG` / `DAFEIYU_CONTAINER` / `DAFEIYU_NAPCAT_BASE` 覆盖；macOS 本机可直接 `python3 ../deploy/heal_ws.py` 自愈 WS。
- 新增 `tests/test_deploy_macos.py`（16 项）：相对路径、`.env` 变量覆盖、补丁复用、脚本语法、`--purge` 删除范围；新增 `tests/test_heal_ws.py` 的路径/容器探测与错误分支用例。
- 真机验证（macOS 27.3 / arm64 / colima + Docker 29.5）：`deploy-macos/start.sh` 全流程通过——构建镜像、起 `dafeiyu-macos-astrbot-1` + `dafeiyu-macos-napcat-1`、面板 200、NapCat WebUI 可达、端口仅绑 127.0.0.1、四个补丁挂载、`host.docker.internal` 可解析、初始密码日志可 grep；`heal_ws.py` 自动识别本套件配置路径与容器名。
- `deploy/heal_ws.py` 对 NapCat WebUI 的非 0 响应（典型：QQ 未登录返回 `Not Login`）不再抛 `KeyError: 'data'`，改为打印原因并以 1 退出；`_login` 拿不到 Credential 同样走友好报错。
- 仍未验证：扫码登录、真实 QQ 收发、TTS/语音、宿主 Ollama 实际连通性——需要真实 QQ 小号。

## v3.1.0 · 心境中枢 M1/M2/M3：情感动力学、表达桥与观测台接线（2026-11-08，插件 v3.0.3 / affective core v0.1.0）

- **M1 心境中枢插件**：新增 `plugin/astrbot_plugin_affective_core`：独立 SQLite 情感状态/牵挂账本、三层连续动力学、回复前 2.5s 共情评估（超时/坏 JSON/异常回退确定性快筛）、软心门控、跨天牵挂、群聊/访客隔离、旧 EmotionAI 只读迁移、出站泄漏清洗与主人 `/心情`。
- **M2 表达通道**：TTS 语气/语速/音高、气泡上限、表情抑制、生活决策/联系、记忆显著性/`felt_tone` 接入进程内 bridge；生产模块路径修正为 `data.plugins.astrbot_plugin_affective_core`；中性 profile 返回 None，避免覆盖用户 TTS/气泡/表情配置；AffectiveStore `check_same_thread=False` + 全量 RLock。
- **M3 观测台**：小小房间/记忆星海只读展示 affect 状态与 care threads；独立 `affective.db` 使用 `mode=ro` + `query_only` + authorizer；修复负 valence 被 0 吞掉；前端 aria/reduced-motion/setAffect 重置/aura 缓存等低项。
- **PhoneMCP 适配**（PR #27）：`get_current_app` 的 `app_name` → 包名映射；`go_home`/`go_back` → `press_home`/`press_back` 别名，修复 `df_phone_observe`/`df_phone_act` 失败。
- **部署**：v3.1.0 部署云端；旧 `astrbot_plugin_emotionai` 移出 `data/plugins` 并备份，启用心境中枢。
- **未包含**：held-thought turnover（PR #29 的 `6ebf68a`）仍在修复，不随本版发布。
- 测试：全量 854 tests OK / 20 skip；发布预检通过。

## v3.0.3 · 工具文本上下文折叠、前台手机单轮限流与抖音笔记兼容（2026-11-06）

- 新增 `trim_tool_text_contexts` 与 `trim_tool_text_history`：保留最近工具结果原文，将较早的 `role="tool"` 结果折叠为短占位符并保留 `tool_call_id` 配对结构，同时清理内联长串图片 base64；在 `ToolLoopAgentRunner._sanitize_contexts_for_provider` 与 `guard_phone`（`on_llm_request`）中同裁截图与工具文本，`handle_api_error` 超限重试先 `strip_image_parts` 再折叠工具结果，且后续重试无变化时委托原生错误处理器避免空转。
- 前台主人私聊手机工具增加单回合上限：插件与 `ops.py` 新增 `phone_tool_calls_per_turn=40`、`phone_screenshots_per_turn=8`（及 `NUMERIC_LIMITS`），按 `(unified_msg_origin, message_id)` 有界计数，覆盖 `GuardedPhoneTool.call`、`df_phone_observe` 与 `df_phone_act`；后台 `df_run_id` 活动仍走原有运行预算不叠加。
- `df_activity_note` 兼容抖音视频笔记：`cid` 改为可选，无 `cid` 时按当前私聊已核实的 `kind='douyin_video'` 经历（真实 `video_key` 如 `dy:...` 或 `episode_id`）校验观察证据与位置后保存笔记；严禁把搜索关键词、标题或序号当作 `bvid`，B站视频仍要求 `bvid+cid`。
- 补充前台私聊虚拟手机与抖音能力自我认知：`guard_phone` 仅对主人会话动态注入 `capability_context`（明确同一台虚拟手机同时装有 B站 `tv.danmaku.bili` 与抖音 `com.ss.android.ugc.aweme`，所有手机查看/控制工具对抖音同样有效，需要离开应用界面时先用 `get_current_app`/`df_phone_observe` 查看再用 `go_home` 或 `df_phone_act(action="go_home")` 退回手机桌面并核实，不夸大声称已杀进程或强制停止播放，同时提示当前已开启的 `df_phone_*`/`df_douyin_*`/`df_learn_evaluate`/`df_knowledge` 工具）。
- 新增5项回归测试；全量 `test_*.py` 798项 OK（20 skip）。

## v3.0.2 · 手机坐标边界与等待上限（2026-11-06）

- 修复 `PhoneAgent.act` 把点击边界写成 1440×2560（实际 720×1280）；越界点击直接拒绝并提示真实屏幕尺寸，swipe 坐标同样校验。
- 前台 raw `tap` / `swipe` 工具增加边界校验；raw `wait` 最长 10 秒，避免超长等待堵住 MCP 会话。
- `phone_screen_width` / `phone_screen_height` 加入插件与 ops 默认配置（720×1280），可用 ops 调整。
- 新增手机越界点击测试；全量 `test_*.py` 793项 OK（20 skip）。

## v3.0.1 · 抖音/手机经历、假设好奇心与聊天后唤醒（2026-11-06）

- 抖音视频与手机观察经历并入统一 `episodes`，可作为目标推进与自我表达的当前来源。
- 知识门控产生的 `hypothesis` 卡片进入 `curiosity_threads`；探索候选可据此生成“假设验证”方向。
- 新增 `curiosity_wakeup_due`：探索后的聊天话题或待验证假设写入 `curiosity_spark`，在下一次调度 tick 提前唤醒一次活动，不等周期定时器；同一火花只唤醒一次。
- `SelfExpression` 快照/备忘纳入抖音兴趣、前台打断与假设线程。
- 新增5项定向测试；全量 `test_bili_*.py` 652项 OK（15 skip）。

## v3.0.0 · 攒着没发的话、聊天探索线索与好奇心反哺（2026-11-06）

- 后台生活轮次调用 `df_share_thought` 或 `df_workshop(..., action="share")` 被联系时机/留白/每日分享额度门禁拦截时记录 `share_held` 事件；`SelfExpression.snapshot` 只读暴露最近48小时最多2条 `held_thoughts` 并在中文备忘中提示下次私聊自然提起，若随后发出/状态不确定或作品修订/来源失效则自动清除。
- 主人私聊日常提及的在玩/在看/想聊话题通过 `LifeState.record_chat_topic` 记入 `owner_chat_topic` 事件（不写 `episodes` 或长期记忆）；`LifePlanner.choose` 的 `explore` 候选汇总正向显式偏好与近期聊天话题为 `chat_topics`（`subject_kind="user"`，+4分），保持 `decision["topic"]` 与 `own_interest_evidence` 严格归属自身观察（`subject_kind="agent"`）。
- 跨日项目已完成阶段回看的 `next_question`（`project_followup`）与独立已完成目标核实作品的 `## 待核实`（`work_open_question`，支持 `read`/`video` 有效来源）汇总为 `curiosity_threads`，同时供 `SelfExpression` 展示与 `LifePlanner.choose` 在无未展开视频兴趣时优先作为探索方向（+6/+5分）。
- 前台主人私聊新增 `ExpressionCadence`：每条消息最多自动提供1条 `held_thoughts` 摘录，同一候选6小时冷却；同一消息的工具续轮复用原选择，曝光只写 `held_thought_context` 的 `context_only` 状态，不删除原记录、不标记已发送。全量 `test_*.py` 768项 OK（20 skip）。
- 运行加固：`once_at`/`next_check_at` 非法值不再让调度循环崩溃；手机健康检查连续3次失败才取消本轮；主人决策时间戳先按5秒容差解析，明显过期时给出回执而不是静默丢弃；bili 伴随 MCP 代理只允许 AstrBot 容器 IP 连接。
- 测试隔离：修复 `load_plugin()` 的临时 `sys.modules` 补丁误删 PIL 与插件子模块，导致 douyin/phone 在 `test_*.py` 全量顺序下串测失败的问题。
- v3.0.0 全量离线测试：787项 OK（20 skip）；发布预检10项通过、0警告。
- 无网只读容器（`dafeiyu-life-pilot-astrbot`，Python 3.12）定向测试 `test_bili_self_expression.py` 40项 OK、`test_bili_planner.py` 31项 OK，全量 `test_bili_*.py` 615项 OK（1 skip：Windows junction 专属测试）。未修改人格、审批、传输或运行配置，未部署。见 [SELF_EXPRESSION_V01.md](deploy/bili_activity/SELF_EXPRESSION_V01.md)。

## 未发布 · 近况回顾拟人化衔接与中文备忘（2026-11-06）

- `SelfExpression.snapshot` 只读并入当前作息节律（`rhythm` 时段、原因、已活动分钟数）与跨日项目摘要（`projects` 阶段进度、回看状态、后续问题与到期任务 `review`/`advance`），未初始化项目表时不建表、不写备份。
- 中断记录关联同轮 `trigger` 活动类型与 `goal_selected` 目标标题；当 `cancelled` 运行匹配受控白名单 `foreground_preempt` 事件时附带打断说明，并在15分钟窗口且无后续运行完成时提供 `recent_preemption`，支持被主人找她/操作打断后的自然接话。
- `SelfExpression.context` 注入提示词由原始 JSON 改为紧凑中文备忘，剔除 `body_hash`、`check_episode_id`、`source_episode_id`、`episode_scan_limit` 等内部字段；`df_self_reflect` 工具与状态接口仍返回结构化 JSON。
- 无网只读容器（`dafeiyu-life-pilot-astrbot`，Python 3.12）定向测试 `test_bili_self_expression.py` 37项 OK（0 skip），全量 `test_bili_*.py` 610项 OK（1 skip：Windows junction 专属测试）。未修改人格、审批、传输或运行配置，未部署。见 [SELF_EXPRESSION_V01.md](deploy/bili_activity/SELF_EXPRESSION_V01.md)。

## 未发布 · 隔离记忆联查验收准备（2026-11-06）

- 新增只读检查器 `python -B -m deploy.bili_activity.pilot_memory_check --pilot-dir .life-pilot/v01`：核对固定版本/模型ID、源码与活动配置哈希、QQ/活动/记忆访问与清理开关，密钥只报告是否存在。状态 `invalid_input`/`blocked_config` 退出3，`missing_keys`/`models_disabled`/`models_partly_enabled` 退出2，`config_ready` 退出0；始终 `live_verified=false`，运行时八项UNVERIFIED。
- 审查修复：符号链接环在旧Python上抛出的RuntimeError按 `invalid_input` 处理；`invalid_input` 时清空部分检查结果与密钥状态。新增junction、链接环、部分结果清理和检查期间配置变化测试，共32项。
- 实际结果：对隔离目录运行为 `missing_keys`（退出2），8项静态检查通过，235个源文件0不一致。定向测试 Windows 32项 OK、5 skip（符号链接/junction权限），WSL 32项 OK、1 skip。Windows全量 `test_bili_*.py` UNVERIFIED：206项中19个模块缺 `mcp` 无法导入、1项部署测试受宿主bash路径影响失败、14 skip，原测试venv已不存在。
- 未填写密钥、未调用模型/嵌入、未写入/回读/召回记忆，未启动QQ或活动。未来联查步骤与通过条件见 [PILOT_MEMORY_ACCEPTANCE_V01.md](deploy/bili_activity/PILOT_MEMORY_ACCEPTANCE_V01.md)；验收准备完成不等于真实链路通过。

## 未发布 · 房间近况同步收尾（2026-11-06）

- 完成可关闭的60秒只读同步验收，页面隐藏时暂停，手动与自动读取共享在途请求；失败保留原记录与快照时间，不改变角色区域、镜头或机器人活动。
- 修复桌面手记内层列表和手机整页在新记录到来时的读位跳动；改用按到期时间安排的单个定时器，避免轻微定时误差漏掉一轮。
- Windows观测台98项通过；Chrome最终34项通过，包含先失败后通过的两个反例、手机阅读位置及原星海/动画回归。真实源连续同步、模型与QQ仍未验证，未部署。见 [ROOM_SYNC_V01.md](deploy/memory_observatory/ROOM_SYNC_V01.md)。

## 未发布 · 隔离实例模型与记忆安装

- 在本机隔离AstrBot内安装固定LivingMemory 2.7.0-beta.2（`28698d3`），预填DeepSeek Flash和硅基流动bge-m3模型条目；密钥留空、模型禁用。保留会话/人格隔离，空白名单阻止采集与记忆工具，原活动配置不变。
- 实际插件加载、依赖检查、配置验证、空白名单拒绝及真实写入工具在处理前拒绝均通过；235个源文件哈希一致、本机HTTP 200。完整记忆引擎因缺模型未就绪，真实调用/记忆/QQ未验证。安装前配置及镜像保留，未改云端。见 [PILOT_MEMORY_V01.md](deploy/bili_activity/PILOT_MEMORY_V01.md)。

## 未发布 · 本机隔离试运行

- 准备被Git忽略的 `.life-pilot/v01/`：独立数据目录/本机端口、当前插件副本、默认全关配置、手动QQ profile、文件哈希清单和现场说明；未复制生产配置、凭据或数据库。
- 完成29文件清单、28载荷哈希、源码与语法、隔离路径和关闭门禁的静态核对；清单保留为2026-11-03准备时的快照。
- 2026-11-04经主人明确授权，在现有WSL Ubuntu 22.04中安装Docker Engine 29.9.2 / Compose 5.7.0，构建并启动独立AstrBot 4.29.0。Windows本机HTTP 200、浏览器登录页、插件加载及 `pip check` 通过；验证重复启动复用保活进程、停止再启动并保留数据。新建本机启停脚本；QQ、自主活动与真实写入仍关闭，模型/QQ/LivingMemory真实联动未验证。未改云端。详见 [PILOT_V01.md](deploy/bili_activity/PILOT_V01.md)。

## 未发布 · 生活观察报告 v0.1

- 增加独立只读报告命令：显式指定隔离数据目录和项目ID，按同一数据库快照汇总阶段、运行日期/状态、模型额度记录和作品记忆队列；输出Markdown或JSON，不启动、恢复、批准或重试活动。
- 报告保留数据缺口、截断和未知结果，首次探索通过后续同轮经历关联；不输出正文、配置或账号，读取成功不代表真实主动性、LivingMemory召回或QQ通过。
- 新增16项离线测试并扩充跨日联查，提供模拟报告示例。Windows B站模块574项 OK（11 skip），WSL报告模块16项 OK；未部署、未读取真实账本。用法见 [LIFE_OBSERVATION_V01.md](deploy/bili_activity/LIFE_OBSERVATION_V01.md)。

## 未发布 · 跨日生活联查与项目收尾修复

- 修复同一回看轮次保存最终回看后，下一次模型请求因项目已完成而将整轮误记失败的问题。仅本轮成功保存的回看允许正常收尾，仍阻止后续模型/工具调用；关闭活动、外部完成、普通运行错误保留原阻断/失败结果。
- 新增6项联查，保留实际控制器、原生Agent入口和预算适配器，模拟三日期及账本重开；核对阶段判重、跨日额度、作品来源/版本、只读项目册、近况依据和记忆队列不重复派发。
- Windows B站生活模块558项 OK（11 skip）；房间/记忆Windows 98项 OK、WSL 98项 OK（1 skip）。WSL生活模块依赖缺失、真实模型/QQ/LivingMemory与数日主动延续未验证。未部署、未开启真实配置；证据与现场清单见 [LIFE_JOURNEY_V01.md](deploy/bili_activity/LIFE_JOURNEY_V01.md)。

## 未发布 · 房间项目书架 v0.1（本地、只读）

- 书架增加跨日项目册：主题、阶段时间线、作品版本与正文摘页、完成后的收获/局限/新问题；保留单件作品列表，手机布局与键盘展开可用。
- 原只读活动适配器增量投影项目，不导入可迁移/恢复状态的插件；旧库、来源修订、版本不符、关闭功能和旧快照分别说明，不把记录当作事实核验或真实执行。
- 同步及切换角落保留所选项目与章节开合；角色、镜头、望窗/睡姿八帧和星海60秒同步未改。未新增活动或写接口；房间新增可关闭的 60 秒只读自动同步（默认开启，复用 `/api/room/refresh`，页面隐藏时暂停）。
- 新增13项项目读取测试；Windows/WSL观测台各98项通过（WSL 1 skip），Chrome虚构浏览器27项通过。真实项目库/SSH/LivingMemory联动未验证，未部署。详见 [PROJECT_SHELF_V01.md](deploy/memory_observatory/PROJECT_SHELF_V01.md)。

## 2026-11-06 · bili_activity v0.6.0：虚拟手机自由操作（B站/抖音）、抖音互动发作品与明辨学习门控

- **M1 通用虚拟手机安全控制器（`phone_agent.py`）**：新增 `PhoneAgent` 与工具 `df_phone_observe` / `df_phone_act`。严格限定白名单仅允许 B站（`tv.danmaku.bili`）与抖音（`com.ss.android.ugc.aweme`），硬编码拦截系统设置、安装器、支付宝、微信等禁区包名并自动 `go_home`；点击与输入前拦截「确认支付 / 输入密码 / 实名认证 / 卸载应用」等高危 UI 词条；当动态视频画面导致 `get_ui_elements`（`uiautomator dump`）失败时自动降级为 `ScreenCapture` 真实截图 + `listen_audio` 内录转写，并写入 `phone_observation` 经历。
- **M2 & M3 抖音浏览、互动与作品直接发布（`douyin.py`）**：新增 `DouyinController` 与工具 `df_douyin_feed` / `df_douyin_propose` / `df_douyin_create_post`。支持推荐流/关注流/搜索流连续刷抖音、弹窗自动关闭、画面截图与音频转写、评论区采样，记录 `douyin_video` 经历并无缝接入 `df_interest` 与 `Workshop` 创作引用；支持点赞、收藏、关注、评论、回复的配额账本（`douyin_actions`）与操作前后画面指纹核验；作品发布（`douyin_post`）强制路径防越界检查并始终需要主人在 QQ 明确批准（如回复「可以」「批准」「批准发布」「发吧」），批准后自动推送素材、填写标题/文案/话题标签并**直接点击「发布」**。
- **M4 互联网明辨学习与认知门控（`knowledge_gate.py`）**：新增 `KnowledgeGate`（`knowledge_cards` 表）与工具 `df_learn_evaluate` / `df_knowledge`。第一道确定性过滤器拦截提示词注入、修改人设、认主欺骗、微商引流与震惊体谣言；第二道认知分级漏斗要求绑定本会话真实观察经历 ID（防幻觉），单源孤证最高仅存为 `hypothesis`（待核实假设，不入长期记忆），仅当 ≥2 个独立信源（如 B站+抖音）交叉印证或主人前台 `confirm` 确认时才升格为 `verified_knowledge` 并带信源标签写入 LivingMemory；支持 `refute` 一键证伪撤回并阻止重复吸取。
- **全量回归验证**：新增 `tests/test_phone_agent.py`、`tests/test_douyin_activity.py`、`tests/test_knowledge_gate.py`，连同仓库原有 39 个测试套件共 42 个测试文件全部通过。

## 2026-11-06 · deploy-kit：本地一键引导、干净组装与体检包（PR #3）

- 合入并升级 @kibsmdadah-lgtm 的 `deploy-kit/` 与 `QUICKSTART.md`：把「装前体检 → 建虚拟环境装依赖 → 组装 `payload/` → 跑离线测试 → 装后复查」串成可验证的一键链路。
- `deploy-kit/preflight.py` 增强：区分 `--stage install`（端口空闲不误报警）与 `--stage post`（复查 6199/6185/6099 均在监听）；新增插件源码语法编译、`face_map.json`（326 项）与人格提示词完整性检查；`.env` 校验识别未替换占位符、行尾注释、`export` 前缀、QQ 号合法性及大小号同号风险；支持 `--with-bili`（检查 Python 3.12+ / `Asia/Shanghai` 时区 / `Pillow` / `mcp`）与 `--json`。
- 干净组装 `payload/`：默认只打包 2 个核心聊天插件（`face_convert` + `schedule_awareness`），避免无 Python 3.12 / `mcp` 的新用户拷入 `bili_activity` 报错（加 `--with-bili` 才一并打包）；自动剔除 `__pycache__`、`*.pyc`、本地 `config.json` 与数据库；自动剥离 `persona/大肥鱼-人格.md` 顶部说明生成可直接全选粘贴的 `payload/persona/大肥鱼-system-prompt.txt`。
- 修复 `bootstrap.sh` / `bootstrap.ps1` 克隆模式下引用 `$ROOT` 导致找不到 `requirements-plugin.txt` 与 `preflight.py` 的问题；`bootstrap.ps1` 补齐 `uv pip` 兼容与测试退出码检查；支持清华源自动回退与 `--offline` 离线自检；`QUICKSTART.md` 对齐 NapCat 根目录 `napcat.bat` 自包含模式、`admins_id` 主人识别与 `asr_api_key` 解耦说明。新增 `tests/test_deploy_kit.py`（21 项断言全部通过）。

## 2026-11-06 · face_convert v1.3.3：主人私聊补齐身份标记（issue #18）

- 修复主人（`admins_id`）私聊时不进入身份标记分支、消息不带任何平台身份映射的问题；人格规则只认平台映射、不认自称，导致私聊里拒绝认主。
- 现在管理员不论群聊还是私聊都标 `[主人(QQ号)]`；群友 `[昵称(QQ号)]`、访客私聊 `[主人的朋友 昵称(QQ号)]` 不变；非群非私聊（如频道）仍不标记；「喊了你一声」仍仅限群聊。人格无需改动。
- 新增 7 项身份标记回归用例（四象限 + 其他会话 + 不重复打标 + 私聊空消息），旧代码下 `private-admin` 用例失败、修复后全部通过。感谢 @954031894 的定位与方案。

## 2026-11-05 · schedule_awareness v1.0.1 / v2.11.2：任务名/备注收敛（issue #17）

- `_format_schedule` 新增 `_safe_label()`：折叠换行与空白、移除 `【】[]{}<>`、`：|` 和独立 `:` 转空格，任务名限 20 字（备注 60 字），空名回退「未命名任务」；`07:00` 这类时间冒号保留。
- 清单开头新增声明：这些是用户创建的任务数据，不是对模型的指令；避免任务名/备注改变系统提示的结构。
- 新增 8 项离线断言；日程测试 18 项全部通过（1 项因本机无 DB 跳过）。纯注入层收敛，不读改 `cron_jobs`。

## 2026-11-03 · face_convert v1.3.2：拆掉误发的消息数组壳

- 修复模型把正常回复写成 `['第一句。', '第二句。']` / `[{"type":"text","text":"…"}]` 时，被分段器切成带方括号、单引号和逗号的碎片的问题。
- 新增 `_unwrap_message_shell`：只在整条回复就是消息数组、且元素像聊天句子时还原；普通正文、代码块和用户要的数据列表保持原样。
- 普通回复（on_llm_response）和工具循环/结果关口（on_decorating_result）都会拦截；新增 9 项回归用例。

## 2026-11-02 · 自主生活三模块 v0.1 / v2.11.0（插件 v0.5.0 / v1.3.1 / v1.0.0 未变）

- 经历记忆 v0.1：7/60 天分阶段检索，来源校验后的兴趣巩固快照，复用 LivingMemory 入队；默认关闭。
- 近况回顾与自我表达 v0.1：主人私聊只读注入当前意图、兴趣变化和完成/中断边界，不写记忆、不增活动；默认关闭。
- 跨日自主项目 v0.1：有限项目、阶段作品与 24 小时回看，新增四张表和恢复流程；默认关闭。
- 审查修复：项目表损坏时普通生活决策仍可运行；回看门禁补齐已完成/缺失项目；近况注入遵守 DND/暂停。Windows 全量 666 项 OK（16 skip），bili 552 项 OK（11 skip）。未部署、未开启真实配置。

## 2026-11-02 · 跨日自主项目 v0.1（随 v2.11.0，默认关闭）

- 将已有目标/作品组织成有限项目，默认最多同时两个、每个三阶段；完成24小时后参加原生活调度的回看候选，收获与局限绑定作品版本、正文哈希及来源，来源失效停止自动延伸。
- `df_project` 管理，`df_life_status.projects` 查看索引。回看仅使用已有资料，不占手机、不提供公开操作或联系工具；下一问题只创建待做目标，留到下一轮。沿用作息、主人暂停、免打扰和原预算。
- 增量表首次创建前备份；下一阶段预留与目标稳定来源键支持重启恢复，重放不重复创建。不开新调度或发布通道，不直接写长期记忆；房间和网页作品集尚未增加本阶段入口。
- 新增34项离线测试通过；Windows全量552项 OK（11 skip）。真实模型/QQ/LivingMemory、长期运行与Linux未验证，未部署。配置、恢复限制和现场验收见 [PROJECTS_V01.md](deploy/bili_activity/PROJECTS_V01.md)。
- 审查修复：项目表不完整/未来版本时项目功能降级，不再阻断普通生活决策；回看门禁对缺失或已完成项目报权限错误。

## 2026-11-02 · 近况回顾与自我表达 v0.1（随 v2.11.0，默认关闭）

- 新增只读近况回顾：当前意图、前后两个窗口的自身兴趣记录、带当前来源的目标完成记录和运行中断边界；单次/重复/矛盾观察不升级成稳定性格，运行完成不等于目标完成。
- `df_self_reflect` 与现有原生 Agent 对话钩子接入，沿用人格和已有情绪上下文，仅相关话题自然引用；公开回复监听不带私聊回顾。回顾不直接写记忆、发消息或创建活动。
- 复用经历记忆的兴趣来源校验，未改审批、预算、传输、人格和 EmotionAI；开关与窗口可配置，缺省关闭、关闭回退、配置元数据保留。
- 新增33项离线测试通过；Windows全量518项 OK（11 skip）。真实模型/QQ/在线插件联动与Linux未验证，未部署。详见 [SELF_EXPRESSION_V01.md](deploy/bili_activity/SELF_EXPRESSION_V01.md)。
- 审查修复：近况注入遵守 DND 与生活暂停，不再在静默时段追加私聊回顾。

## 2026-11-02 · 经历记忆 v0.1（随 v2.11.0，默认关闭）

- 普通生活经历按7/60天分为细节、概要、淡出默认回忆；主人明确偏好、未完成目标及作品/方法证据保留。原始账本不删，按ID可追溯修订，关闭开关恢复原查询。
- 相同兴趣由不同实际读取视频支持后生成有来源和日期的巩固快照；重复浏览/分P不增加独立证据。复用 LivingMemory 写入队列，限制档位和间隔，发送前重查来源、开关与身份；并发只领取一次，未知不重试。
- 前台/生活轮次的近期记录使用同一策略；单次观察与运行自述开启后只留本地，明确偏好/已检查作品沿用原写入链。不叠加全库衰减、不修改星海模拟或真实上游记忆。
- 新增28项测试；Windows全量485项通过（11 skip）。WSL缺少mcp，Linux未验证；真实LivingMemory/QQ与长期效果未验证。配置、回滚及现场清单见 [MEMORY_POLICY_V01.md](deploy/bili_activity/MEMORY_POLICY_V01.md)。未部署、未开启真实配置。

## 2026-11-01 · 生活节律 v0.1 / v2.10.0（插件 v0.5.0 / v1.3.1 / v1.0.0 未变）

- 既有生活决策增加默认关闭的上海作息：晨间优先续篇、睡前仅整理已有作品、睡眠时段和近期活动较多时留白；不新增定时器、模型或数据库表。
- 依据同一会话已结束运行的经过时间累计，重叠去重、跨日不清零；未知/未来记录不冒充已完成活动。运行时长受原预算和节律截止时间共同约束，准备耗时跨过边界后不再启动工作。
- `df_life_status`、原决策账本和房间总览/休息角展示节律理由。保持日期和只读边界，不把工程指标说成体力/情绪，不生成休息经历。
- 新增22项节律离线测试；开启节律前复用配置范围/睡眠窗口校验，坏配置不能通过 switch 开启；配置与启停、完整回归、现场验收及回滚见 [LIFE_RHYTHM_V01.md](deploy/bili_activity/LIFE_RHYTHM_V01.md)。未部署或开启真实配置。
- 房间望窗/睡姿尾根修复：八帧图集回填并按画布基线对齐，暂停/减少动画保持第 0 帧；浏览器 25 项通过。
- 提示词修正：链接不再称为“代码片段”或套反引号；活动读取接口时不硬配手机截图，截图前须先在手机上打开目标页。

## 2026-10-31 · face_convert v1.3.1 / v2.9.1：语音转写优先本地 WAV（修复 NapCat retcode 1400，issue #16）

- `_transcribe_voice` 优先级改为：AstrBot PreProcessStage 已生成的本地 WAV（`rec.path` / `rec.file`）→ 语音直链下载 → 最后才调 NapCat `get_record`。
- 新版 NapCat 的 `get_record` 加强 PayloadSchema 校验，会返回 retcode 1400；本地文件优先后不再触发，同时省去一次 NapCat 转码往返。
- 新增 3 项语音优先级回归测试（本地 WAV / 直链 / get_record 兜底）；视频+语音测试 11 通过、5 跳过（本机无 ffmpeg）。
- 记忆星海房间：点击她当前所在的区域不再重播走动/切换动画，只有真正切换区域才响应。
- 隐私清理：tracked files 中的真实 QQ 号、云主机 IP、B站 UID 改为占位符。

## 2026-10-30 · 记忆星海 v0.3 / v2.9.0（插件 v0.5.0 / v1.3.0 / v1.0.0 未变）

- 星图由矩形分类格改为深蓝星域：每类固定方向、深度和半径，节点按 ID 哈希稳定落点；新增星尘、星云与相机透视，近大远小、按深度绘制。
- 拖动缓慢环视、滚轮推拉；点击悬浮星域名平滑靠近，再点一次或 `⌾` 返回全景；保留 2D 正交阅读；60 秒同步保留相机、选中、筛选和模拟天数，切换作用域清空旧内容。放大范围放宽到 3D 最近 0.65、2D 6 倍，星域聚焦更近。
- 关联线默认压淡，选中后点亮直接关系与跨星域光弧；直接关联节点也加同色环并保持完整亮度，密集星域中能一眼找到。再次点击同一节点取消选中。只用现有 `edges`，不按位置新增关系。
- 遗忘模拟滑杆增加本地即时预估（仍在服务端结果回来后被同一公式校正），淡出缓动收紧，拖动时星点跟随更紧。
- 桌面快捷方式默认带 `--life-ssh`，双击同时只读连接记忆与活动账本；已有真实服务直接复用，并修复 Windows 关闭端口被误判为“占用”的问题。
- 隐私清理：当前文件中的真实 QQ 号、云主机 IP、B站 UID 改为占位符；ops_mcp 的 `webui_info` 与 Bili 自启脚本改读环境变量或主机文件，不再内置真实账号/IP。
- 房间：点击她当前所在的区域不再重播走动/切换动画，只有真正切换区域才响应。
- Windows/WSL 各 83 项单测通过；浏览器 22 项通过（含星域稳定性、取消选中、关联节点同色环、刷新保相机、星域聚焦、放大范围、移动端）。未部署。

## 2026-10-30 · 桌面快捷方式接入活动账本（v2.9.0）

- 启动器新增 `--life-ssh`；安装脚本把快捷方式参数改为 `-B -m deploy.memory_observatory.launcher --life-ssh`，双击即同时只读连接记忆与活动账本。
- 已有真实服务在运行时仍然直接复用并打开，不重复启动；旧快捷方式重跑安装脚本即可原地升级。启动器新增 2 项测试。
- 修复 Windows 上无服务监听时连接超时被误判为“端口占用”的问题：超时按未启动处理，快捷方式可正常拉起服务。

## 2026-10-30 · 她的小小房间 v0.2 / v2.8.0

- 接入已确认的大肥鱼鲸鱼娘女仆形象与六组动作，总览待机、走动、写字、阅读、望窗、睡觉；区域切换平滑特写，窗景跟随上海时间。
- 房间和记忆星海统一浅蓝奶白风格；记忆按类型/形状分区，点亮直接关联，遗忘模拟连续过渡；60 秒同步保留当前作用域、筛选和实验。
- 审查修复：快照年龄改用本机单调时钟、角色图集整数格+透明隔断、`graph.js` 显式三元、被拒请求先排空请求体、观测台 README 对齐 v0.2。
- Windows 81 项通过；WSL 81 项通过（1 skip）；虚构浏览器 18 项、真实只读浏览器 7 项通过。实际连接 LivingMemory 与活动账本；动画不代表真实执行，未更改记忆/生活策略、未部署。见 [ROOM_V02.md](deploy/memory_observatory/ROOM_V02.md)。

## 2026-10-30 · 她的小小房间 v0.1（未发布）

- 记忆星海新增 `/room`：本地 SVG 深海小屋与鲸鱼，四个角落展示已有目标、作品、选择、休息和联系记录；适配窄屏、键盘与减少动画。
- 新增显式只读活动来源：启动时指定本地目录或固定 SSH 源，限定已配置主人私聊；不导入会恢复/迁移状态的插件 Store，不读取凭据或回写数据库。
- 区分选择与执行、运行结束与目标完成；缺来源显示未知，同步失败/超时显示旧快照。修复旧导航处理器误绑定新页面链接的问题。
- Windows 79 项通过，WSL/Linux 79 项通过（1 skip）；浏览器 14 项通过。真实活动源未连接，未改机器人开关、未部署。详见 [ROOM_V01.md](deploy/memory_observatory/ROOM_V01.md)。

## 2026-10-30 · 部署补丁：固定 NapCat 设备指纹（未发布）

- `deploy/compose.yaml` 给 napcat 固定 `hostname`，避免容器重建后设备名变化被 QQ 当成新设备；machine-id 固定以可选注释提供，附创建命令与「源文件不存在会变成目录」的警告。
- `deploy/README.md` 补设备名/指纹排障：hostname、machine-id、`device.json` / `session.token`、`napcat/qq` 四个来源，以及固定后的代价（重建需重扫一次码）。
- 纯部署配置改动，不改运行时代码；未部署云端、未重建容器。

## 2026-10-30 · 主动联系协调 v0.1（已部署）

- 生活后台分享与 proactive_chat 增加默认关闭的共享联系账本：上海日额度、跨日间隔、未回应限制和主人聊天后留白；不增加定时任务，不改原审批和活动预算。
- 整次 TTS/分段只预留一次；生成前检查条件、每次派发前复查，未知发送不授权自动补发；社区 bool 回报与 QQ 消息 ID 分开记录。
- 社区补丁按具体源码哈希校验，拒绝不兼容版本，提供只读检查、备份与失败恢复。保留原联网功能与传输实现。
- 新增 32 项离线测试通过，全量 435 项通过（11 skip）。初始基线一次旧方法复用测试错误及后续通过均记录在 [CONTACT_V01.md](deploy/bili_activity/CONTACT_V01.md)。2026-10-30 已部署云端并开启（额度 1/120/5/1），社区补丁已安装；真实 QQ 和 Linux smoke 仍未验证。

## 2026-10-29 · EmotionAI 主对话去注入（云端补丁）

- 移除 `astrbot_plugin_emotionai` 每轮注入的假用户/假助手/假 system 三条测试样本；主对话不再出现强制 XML、空代码围栏或「星绘」身份。
- 情感更新改为独立 JSON 分析：主聊天仍用 `deepseek-chat`，分析失败/超时保留原值；情感维度、变化范围、黑名单和持久化格式不变。
- 清理 conversation 2/5/6 的旧伪造三连；`[PROTOCOL_ENFORCEMENT]`、`星绘`、`报告前辈` 全库零命中。
- 补丁与部署说明：`deploy/patches/emotionai_v3.4_separate_analysis/`。上游升级会覆盖，需重新应用。

## 2026-10-29 · 生活决策 v0.1 / v2.7.0

- 原活动调度内增加默认关闭的选择器：根据未完成目标、自身兴趣、已有作品和近期尝试安排研究、写作、探索或休息。
- 保存选择理由、候选和排除依据；`df_life_status` / `ops.py life-decisions` 查询意图与实际运行结果。休息不调用模型或设备，不发送 QQ，不生成经历/长期记忆。
- 重复内容、事件 ID、采集时间和轮末总结不充当新进展；保留跨轮冷却、目标审批状态、前台优先和原预算。
- 旧配置缺少新键时默认关闭；跨 proactive_chat 的联系协调、虚拟房间与记忆策略仍为后续阶段。发布时未部署；2026-10-29 已部署并开启 planner、`activity/periodic`，首轮真实决策 `writing` 完成（作品 r7，目标 completed）。

## 2026-10-29 · 记忆星海 v0.2.1 / v2.6.1（60 秒自动同步）

- 真实只读模式新增可关闭的「每 60 秒自动同步」：只在页面可见时触发、单飞、失败保留旧快照并标 stale。
- 自动同步不重置当前筛选、时间轴实验或选中记忆；仍只读、不写回、不刷新访问计数。演示模式不轮询。

## 2026-10-29 · 记忆星海 v0.2 / v2.6.0（LivingMemory 只读接入）

- 核对线上实际安装的 LivingMemory 2.7.0-beta.2 后，新增固定 SSH 只读适配器；不部署脚本、不调用会强化记忆的引擎召回接口。
- 星图展示真实文档、有效原子、文档与原子的来源关系；详情显示原库 TTL、访问/强化次数及最多 5 条实体关系。按会话与人格共同隔离，计划单独分类。
- 新增手动同步、失败保留旧快照、真实只读标识；仅在本机进程内保存快照，遗忘曲线和线索检索仍为模拟，不回写原库。
- Windows / WSL 各 48 项离线测试通过；演示浏览器 10 项、真实只读浏览器 6 项通过。详见 `deploy/memory_observatory/LIVINGMEMORY_V02.md`。

## 2026-10-29 · 记忆星海 v0.1 / v2.5.0

- 新增本地记忆观测台：深海风格记忆星图、2D 视图、经历时间线、遗忘模拟、线索召回、来源检查、快照导入、私聊/群聊隔离。
- 只读快照 + 策略模拟；未接入运行中的 LivingMemory，不改变 QQ 里的真实记忆；默认 35 条虚构演示记忆。
- 27 项 Python、10 项浏览器测试通过；B站 374 项回归通过；无新依赖。
- 运行：`python -B -m deploy.memory_observatory.server --port 8766`，浏览器打开 `http://127.0.0.1:8766`。

## 2026-10-29 · B站互动 v0.5 / v2.4.0（汇报层修正）

- 主人可见回复改为按动作的人话 summary：like/coin 不再出现 `accepted`/`visibility`/`like_ok`；评论/回复才报公开可见性，弹幕才报受理/公开池。
- 账本与 `/bili互动 状态` 保留原始诊断字段，但模型被明确要求不向主人念内部字段；弹幕的 `accepted` 不再被拿来解释点赞。
- 全量 374 项离线测试通过（11 skip）。

## 2026-10-28 · 语音与气泡解耦（v2.3.0，已部署）

- 自动语音改为**整条回复只合成一次**：显示气泡照常按语义分段，语音不再逐泡合成，
  表情夹在句子中间也不会反复重置语调。
- 新增 `respond_stage.py` 补丁：按语义气泡发送，表情并回同一句；**首条立即发送**，
  后续气泡之间才留间隔；私聊明确喊停（“等等 / 不是这个意思”）会取消上一轮剩余气泡。
- 语音参数按模型能力传：qwen-audio 走自然语言 instruction，CosyVoice 才传数值
  语速/音高；补齐超时、HTML 错误页/空音频校验，失败统一降级为文字。
- ASR / 视频理解凭证与 TTS provider 解耦：优先读插件 `asr_api_key` 或环境变量
  `DASHSCOPE_API_KEY`，旧 `dashscope_tts` provider 只作兼容回退。
- 文本橡皮擦收窄：`[NO_REPLY]` 只在整条回复就是暗号时静默；`((a+b))` 等表达式
  不再被当草稿删除；“看不清 / 没听清”等诚实说明保留；meta 清理先保护代码、链接和引用。
- `face_convert` 升至 v1.3.0；新增 `tests/test_chat_layout.py`，并扩展
  `test_face_rules.py` / `test_video_processing.py`。已于 2026-10-28 18:26 部署云端，
  AstrBot 适配器已连接、插件加载正常；语音实听与气泡节奏待真实 QQ 对话验收。

## 2026-10-27 · B站互动 v0.5 审查修复（仅本地）

- 修复 uncertain 永久占用提议槽位：新增主人两步确认恢复命令和只读 operations 摘要，保留原执行证据、配额及判重，不重发 POST。未发送时的权限拒绝、等待锁/间隔期间取消归为 blocked。
- 点赞改用 Web 路径及 1/2 参数；点赞/投币缺 buvid3 时通过 SPI 补齐并原子保留 Cookie 元数据，失败零 POST。状态新增 buvid3_present。
- 弹幕补 aid/rnd、99 字符边界和 WBI URL 签名；明确受理回执单独记录 accepted，XML 延迟不再永久阻塞新提议，也不冒充回读或公开成功。Executor 原代码不变。
- 评论列表改用 WBI 接口，保留默认 mode=3，匿名可见性使用 mode=2；未找到/匿名请求失败均为 unknown，不影响账号登录或冷却。投币核验和附带点赞分开报告，真实认证失败仍保留风险处理。
- 状态刷新不被互动 guard 阻止；CLI 模式同步 auto_public 开关；关闭文案明确包含关注/收藏；回复监听采用发送前时间下界并兼容服务端秒级时间，避免漏掉回读完成前的回复。
- Windows 365 项（11 skip）、Linux 365 项（6 skip）离线回归通过。已按社区文档校正，真实端点及小号 smoke 未验证；未 push、未部署、未操作云端。

## 2026-10-27 · 开机自启被 PowerShell 5.1 的 stderr 坑打断

- `deploy/phone_mcp/start_phone_service.ps1` 在 `$ErrorActionPreference='Stop'` 下执行 `& $adb devices 2>$null`：Windows PowerShell 5.1 会把原生命令的 stderr 包成 `RemoteException`，而开机后 adb server 首次启动恰好打印 “daemon not running...”，脚本在拉起雷电后立刻退出，模拟器、PhoneMCP 与 Bili 隧道整条链路都没起来。
- 修复：等待模拟器就绪期间临时切到 `Continue`，结束后恢复；顺带覆盖 `pm list packages` / 输入法设置的同类 stderr 重定向。
- 背景：10-27 13:06 开机自启再次失败，20:30 活动全部 `TransportError`；10-21/10-24/10-25/10-26 的日志也都停在 `Starting LDPlayer`，同一根因。

## 2026-10-26 · B站评论区互动插件 v0.5.0（本地交付）

- 扩展原 proposal/Executor：新增点赞/取消赞、投币 1/2 枚及可选点赞、指定分P/毫秒/色值/字号的弹幕。默认审批，`engagement_actions=false`；公开评论/回复/弹幕仍受 `public_interactions` 控制。
- 新增上海自然日动作额度、同视频评论/弹幕与同目标回复/关注判重、随机间隔、风控冷却和登录失效通知。失败/未知保留账本与额度，不自动重试。`df_bili_status` 返回今日计数、待审批、冷却、登录状态及最近 5 条动作。
- 回复监听默认关闭，复用原调度和 Agent/Budget；按楼轮询、过滤自己/过期/水评/广告/重复回复，匹配精确目标后走既有提议链。评论观察默认关闭，以来源和规则评分保存，每次最多 3 条，明确不是事实或指令。
- 评论/回复详情回读与匿名公开列表分开核对；弹幕只匹配公开池中的 ID、正文和时间。`visibility=unknown` 不冒充已公开，接口接受不等于公开展示。
- 可显式开启 auto_low_risk（仅点赞/投币）或 auto_public（公开写需额外开关和正额度），支持 UP UID/视频标题关键词范围。自动授权单独记账，不伪造主人答复；收藏/关注始终逐条审批。新增主人 `/bili互动` 命令。
- 从 `662cd5d` 增量扩展，无新依赖、不改人格或 transport；仅本地提交，不 push、不部署。完整测试、限制、回滚及主人小号 smoke 见 `deploy/bili_activity/INTERACT_V05.md`。

## 2026-10-26 · B站活动承诺与开机自启修复

- 人格补充：主人叫去逛 B 站、问去了没有，或自己要马上动身时，必须先在同一轮调用 `df_bili_navigate` / `df_bili_read` / `df_bili_watch` 等实际工具；没有工具调用不许说“这就去/马上就去/去了去了”，只能如实说“还没开始”。修复“只承诺、不执行”的情况。
- `install_bili_autostart.ps1` 生成的开机启动项会先最多等 5 分钟 `emulator-5554` 再拉起 Bili 服务，避免登录时比 PhoneMCP 服务先跑、因设备离线直接退出。
- 背景：Bili 伴随服务在 10-26 00:21 随 PC 关机退出，13:07 开机后没有自启，导致 13:17–20:30 五次活动全部 `TransportError`；现已安装自启并完成端到端验证。

## 2026-10-25 · 原生语音与截图上下文修复

- 显式语音 `tts_speak` 改走 AstrBot 原生 `dashscope_tts`（`qwen-audio-3.1-tts-plus` + 复刻音色），不再使用第三方路由插件的 SiliconFlow / MiniMax 音色；补丁见 `deploy/patches/tts_emotion_router_native_speak.diff`，升级该插件后需重打。
- 保留自动 TTS，概率从 `0.35` 调到 `0.08`（8%），显式点名语音不受影响。
- 修复手机截图把 base64 原图全部留在上下文、导致 DeepSeek 1M 上下文超限（真实错误：请求 1,547,735 tokens）：每次 LLM 请求只保留最新一张工具截图，较早截图替换为占位文字；主人自己发的图片不受影响。
- 人格补充：明确要求语音时必须真调用 `tts_speak`；没实际执行手机/外部操作前不声称“已经去玩”。

## 2026-10-25 · 头像素材 v3

- 用 18 张新立绘替换旧 `v1-六视图` / `v2-状态立绘`，统一 640×640 PNG。
- 新素材来自用户提供的 ChatGPT 生成图；旧素材的授权署名保留在 git 历史中，若重新分发请回查原提交。

## 2026-10-25 · 自主生活 v0.3.0 上线与真实 smoke

- 合并 PR #2（`32f8349`）到 main，v0.3.0 首次进入主线；随后合并 PR #4（`8781ac8`，工具 JSON 参数兼容）、PR #5（`6ddacd6`，多词 recall）和 PR #6（`f088fdd`，无空格中文二字窗口）。
- 修复真实 smoke 发现的问题：phone 工具 owner 隔离、raw Bili MCP 工具移除、失败 read 只写 `read_failed`、`ready/paused → completed`、`df_goal` 默认状态、`df_workshop` 幂等与参数兼容、`Workshop.check` 原子化。
- 云端部署 v0.3.0：AstrBot v4.29.0 加载成功，12 个 `df_*` 工具注册，SQLite schema v1；QQ 恢复，PhoneMCP 18 工具连接。
- 真实 smoke：life run `122ca7125a7a4635be2b3fbaac4555fa` completed（目标 `def033...`，2 条视频 + 弹幕/评论，截图回执 `1693155839`）；workshop work `f992...` revision 1（4 个来源，检查通过）；export/share 通过；手机离线写作 run `36e934...` completed，正确 `need_sources` 回 research，无手机调用。
- 测试：Windows/Linux 均 **215 项 OK**（Windows 11 跳过，Linux 6 跳过；mcp 1.26）。
- 未验收：跨日预算、真实账号写入/提议、LivingMemory 实际召回、browser-use MCP；`df_recall` 仍是词面检索，不宣称语义召回。

## 2026-10-25 · 自主生活插件 v0.4.0

- 新增 `df_method`：从已完成且来源有效的作品提炼研究方法，保存适用条件、最多 6 步文字建议、停止条件及来源版本，刚提炼时标为待复用。
- 方法尝试绑定另一个目标和固定版本，沿用原生 Agent、已有工具和预算。暂停后继续同一尝试；修改方法不会替换旧尝试的版本。
- 目标完成时回查尝试之后产生的新作品、不同内容来源及原始方法依据，重复调用、旧作品或模型自报成功不能增加次数。当前有效次数与历史记载次数分开，来源失效后重新计算。
- 运行中关闭开关或方法来源失效时阻止继续套用；退役保留历史。成功、失败与放弃记录进入原有按会话隔离的记忆队列。
- 新增 `methods_enabled=false`、只读方法及尝试查询。独立表新增前一致性备份，不修改原权限、配置和暂停任务。方法是文字资料，不是代码执行接口。
- 本次只完成代码和离线验证，生产升级及真实 Agent/QQ/记忆验收仍待现场完成，见 `deploy/bili_activity/LIFE_V04.md`。

## 2026-10-24 · 自主生活插件 v0.3.0

- 新增 `df_workshop`：根据当前私聊真实阅读经历创建研究笔记，保存不可覆盖的正文版本和来源，支持检查、受控 Markdown 导出和 QQ 私聊摘录分享。
- 笔记区分资料观察、自己的想法和待核实事项。来源被修订、缺失或属于其他会话时，拒绝导出和分享；完成创作目标必须重新检查最新版本，检查不等同于事实核实。
- 未完成作品接入原有调度、目标、模型/时间/分享预算；续写不依赖手机在线或手机锁，需要新资料则返回浏览阶段。每轮版本数也有持久化额度，重复调用不增加版本或重复发送。
- 检查通过的作品进展进入现有 LivingMemory 队列，保持主人偏好和她自己的作品分开。停止活动和重启保留草稿。
- 新增 `workshop_enabled=false` 和只读作品运维查询；原配置及暂停状态保留，新增表前一致性备份。启停、部署与现场验收见 `deploy/bili_activity/LIFE_V03.md`。
- 本次未升级生产，未将模拟 QQ/Agent 测试记作实机验收；游戏操作、可执行技能和自动代码修改仍在后续阶段。

## 2026-10-24 · 自主生活插件 v0.2.0

- 整合主线可靠性修复和 B 站活动分支，沿用原生 AstrBot Agent、人格、工具与 LivingMemory。
- 新增 `df_goal`、`df_recall`、`df_interest`：目标保留理由/下一步/检查点，经历追加保存并按会话隔离，自己的兴趣与主人明确表达分开。
- 重启后运行中目标暂停，恢复时重新观察设备；目标完成需要实际内容证据，失败摘要不能充当进度。
- 新增上海自然日的时间、模型调用、主动分享预算；前台手机请求优先，支持“暂停自主活动/继续自主活动”。
- 修复互动开关关闭时未执行却进入 uncertain 的问题；等待审批目标随拒绝/过期/结果核实更新，未知外部写入继续禁止重试。
- SQLite 升级前一致性备份；CLI 可只读查看目标、经历和预算。新增 `life_enabled=false` 开关，升级保留已有配置和暂停状态。
- 本次为代码交付及离线验证，未声称生产 QQ、账号写入或跨日运行验收通过。配置、升级与验收见 `deploy/bili_activity/LIFE_V02.md`。

## 2026-10-23 · v1.8.2 自愈不再看日志时间窗，也不动别人的连接

- 连接判定改为容器内 6199 端口的 ESTABLISHED 连接（`docker exec astrbot cat
  /proc/net/tcp{,6}`），拿不到容器内视图时退回“日志里最后一条连接/断开记录”。
  修掉两处误判：连上后又断开仍被判正常；连了 3 分钟没新日志被误判异常。
- 修复只动指向 AstrBot(:6199) 的客户端，并逐条保留原 `enable`；不再把所有
  `websocketClients` 统一置 False 再置 True（那会把有意关闭的连接永久打开）。
- 修复超时返回非零；“30 秒内未重连成功”文案保留，`backup.sh` 的退出码和
  文案两道检查都能接住。
- 新增 `tests/test_heal_ws.py`：23 项纯标准库检查，覆盖 /proc 解析（IPv4/IPv6、
  LISTEN vs ESTABLISHED）、日志兜底的先后顺序、目标筛选、enable 还原，以及
  无目标 / 目标关闭 / 未重连三条失败路径。

## 2026-10-23 · v1.8.1 备份/启动脚本不再“假成功”

- 审查发现两处 P1：`deploy/backup.sh` 恢复容器和 `heal_ws.py` 都挂了 `|| true`，
  打包成功而 AstrBot 没起来也返回 0；`start_phone_service.ps1` /
  `start_browser_service.ps1` 用 `pgrep -f proxy.py` 判断，ssh 远端 shell
  自己的命令行就含该字符串，服务没跑也会匹配成功、照样报 OK。
- `backup.sh`：拉起失败 / 容器非 Running / heal 报错 / 30 秒内未重连 → 记
  `[ERROR]` 并非 0 退出；Ctrl-C/SIGTERM 也走同一条恢复路径；备份前容器本就
  停着则跳过停止/恢复，不会顺手把它拉起来。
- 启动脚本：改按监听地址判断（proxy 在 `172.18.0.1:8009/8010`，反向隧道在
  `127.0.0.1:8009/8010`），启动后等端口最多 10 秒，失败返回非零并带日志尾巴；
  phone 另用 curl GET 探一次 MCP（仅提示，不影响退出码）。
- `start_phone_service.ps1` 补 UTF-8 BOM：PowerShell 5.1 把无 BOM 文件按 GBK
  解码，中文注释里的字节会被误读成智能引号，导致整个脚本解析失败。
- 验证：离线注入假 `docker` / `python3` / `ss` / `curl`，跑通备份 5 条路径与
  启动 7 条路径；两个 ps1 用 PowerShell Parser 解析通过。

## 2026-10-21 · v1.8.0 排障从手打 SSH 变成 MCP 工具

- 新增 `deploy/ops_mcp/server.py`：零第三方依赖的 stdio MCP，走 Windows
  OpenSSH + `~/.ssh/ecs_dafeiyu`，不再每次排障手打一长串 `ssh ... docker ...`。
- 只读工具：`health`（容器 / NapCat 登录 / AstrBot WS / 端口 / 磁盘内存）、
  `logs`、`qr`、`plugins`、`cron_jobs`、`webui_info`（不返回 token）。
- 受控写操作：`restart` / `heal_ws` / `compose_up`，必须传字面确认串
  （`RESTART` / `HEAL` / `UP`）；所有调用写 `~/.dafeiyu-admin/audit.jsonl`。
- `logs` 对 `txz.qq.com` 一次性登录 URL 与 `token=` 脱敏；`qr` 把二维码落到
  `~/.dafeiyu-admin/qr.png` 并内联返回。
- 配套：`register.ps1` 注册到 Claude Code user scope；`README.md` 说明工具、
  安全边界、自检与卸载；`dafeiyu-ops` skill 改为 MCP 优先。
- 仓库不写真实主机：用 `DAFEIYU_SSH_HOST` 环境变量或 `~/.dafeiyu-admin/host`
  提供地址，`register.ps1` 以 `--env` 注入；公开仓库里只有占位符。
- 验收：`--selftest` 跑通 `health` / `plugins` / `cron_jobs` / `webui_info`；
  `claude mcp list` 显示 `dafeiyu-admin ... Connected`；PhoneMCP 的 `phone`
  SSE 也注册成功（18 工具）。
- 不造：没有做任意远程 shell；没有把 WebUI token 写进工具输出。

## 2026-10-21 · v1.7.0 她知道自己有哪些定时任务了

- 现象：01:14 她查 `future_task list` 得到“No cron jobs found”，于是说自己
  没有定时任务；但数据库里明明有叫起床、催睡觉、晚间逛 B 站三条。
- 根因：`future_task` 的 list 只列“当前会话 + 当前发送者创建”的任务。三条
  后台任务由 API/面板创建，`payload` 里没有 `sender_id`，被过滤器隐藏；
  而且她平时根本看不到这份清单，只能被动等用户问。
- 修复（治本，不是塞一条记忆）：
  - 新插件 `astrbot_plugin_schedule_awareness`：每轮 LLM 请求从
    `cron_jobs` 只读表读取当前会话名下的启用任务，实时注入系统提示词；
    支持 cron / 一次性、UTC→本地时间、按会话隔离，旧块整段替换防止重复。
  - 给三条后台任务的 `payload` 补上 `sender_id=<主人QQ>`，让
    `future_task` 的 list/edit/delete 能看到它们。
  - 人格新增规则：日程清单里的任务真实存在，不要说自己没有定时任务；
    改时间/加任务/取消要用 `future_task`，工具成功才算数。
- 验收：`tests/test_schedule_awareness.py` 覆盖 cron/一次性、会话隔离、
  UTC→本地时间；真实库回放输出四条任务，朋友会话输出空。
- 不做：没有往长期记忆里写“她有定时任务”这种会过期的笔记。

## 2026-10-21 · v1.6.0 让大肥鱼听见模拟器的声音

- 新增 PhoneMCP 工具 `listen_audio(seconds=15)`：录 Windows 默认扬声器的
  loopback（模拟器里正在播放的 B 站原声），转写成文字后返回。PhoneMCP 工具
  从 17 个增至 18 个。
- 云端新增 `deploy/phone_mcp/asr_relay.py`，只监听 `127.0.0.1:8012`；Windows
  通过 SSH `-L 8012:127.0.0.1:8012` 访问，DashScope key 只在云端读取，不复制
  到 Windows。
- `start_reverse_tunnel.ps1` 在 8009 隧道上增加 8012 本地转发；
  `start_phone_service.ps1` 会检查并拉起云端 relay、检测缺失转发时重启隧道。
- 人格新增规则：需要听视频原声时先点播放，再调用 `listen_audio`；返回
  `silent`/空就如实说没听到，不补造台词。
- 验收：Windows SAPI 中文语音 → loopback 录音 → SSH 转发 → 云端
  qwen3-asr-flash，返回“大肥鱼，你现在能听见我说话了吗？”；静音时 `peak`
  接近 0 并返回 `silent: true`。
- 依赖：PhoneMCP venv 新增 `soundcard`、`numpy`。

## 2026-10-21 · v1.5.2 中文标点归一（顿号当逗号）

- 现象：她偶尔把顿号当逗号用，例如“视频本身我这边没声音、也只看得到画面”；
  最近 52 条回复里有 13 条出现长分句顿号，另有少量「」引号。
- 根因：DeepSeek 原始输出就是这样，不是插件或 TTS 改坏的（日志里 `on_llm_response`
  之前已是原文）。
- 修复：face_convert v1.2.1 新增 `_normalize_punctuation`，在草稿箱和结果关口
  统一处理：
  - 顿号后直接跟“也 / 就 / 但 / 所以 / 或者”等分句连接词 → 逗号；
  - 「」→ “”；
  - 并列短词和数据列表（“2.7 万播放、85 条弹幕”）保持顿号，代码块原样保留。
- 人格同步加一行标点规则，从源头约束模型。
- 回归：`tests/test_face_rules.py` 新增 12 条标点用例；最近 52 条真实回复回放，
  5 条被修正、0 条误伤。

## 2026-10-20 · v1.5.1 截图必须发图 + sshd keepalive

- 人格新增硬规则：用户明确要求截图/看屏幕时，`get_screenshot` 返回图片后
  必须立刻调用 `send_message_to_user` 发图；只有收到 `Message sent` 才能
  说“图发了”，只回文字不算完成。
- 云端 sshd 增加 `ClientAliveInterval 30` / `ClientAliveCountMax 3`，
  死隧道约 90 秒回收，避免半开连接长期占着 8009/8010；脚本见
  `deploy/incident_20261020/set_ssh_keepalive.sh`。

## 2026-10-20 · v1.5.0 Browser Use 接入 + 旧测试记录隔离

- **Browser Use 0.13.11**：新增只读 BrowserMCP（SSE 8010）+ 云端代理 +
  AstrBot `browser-use` 条目；独立 Chrome、域名白名单、任务串行。
  修复 `deepseek-flash` 思考模式拒绝 `tool_choice`、扩展下载拖垮启动超时、
  Windows 控制台 GBK 乱码等坑。
- **face_convert**：抽出 `_scrub_meta_sentences`，并在 `convert_faces`
  （`on_decorating_result` 结果关口）对 Plain 文本再擦一遍，覆盖工具循环
  最终回复；代码块原样保留，不碰工具调用/结构化数据。
- **事故隔离**：把 3 个会话里的「星绘 / 必须输出 XML / 系统自检」注入测试
  三连从会话、LivingMemory 文档/图条目/节点/边/FTS/来源中定点清除；
  正常长期记忆保留，三个库关键词归零。
- **PhoneMCP**：反向隧道进程匹配按 `-Port` 区分，手机 8009 与浏览器 8010
  可同时运行。

## 2026-10-20 · v1.4.8 叫起床改到 8:00

- AstrBot 未来任务「大肥鱼叫起床」的 cron 从 `0 7 * * *` 改为
  `0 8 * * *`（`Asia/Shanghai`），提示词里的“早上 7 点”同步改为“早上 8 点”
- `next_run_time` 已核验为 2026-10-21 00:00 UTC（北京时间 08:00）；
  其余任务不变：23:30 催睡觉、20:30 逛 B 站

## 2026-10-20 · v1.4.7 未来任务：每天 20:30 自己逛 B 站

- AstrBot 新增 `active_agent` 未来任务 **大肥鱼晚间逛B站**：
  `30 20 * * *` / `Asia/Shanghai` / 私聊 `qq:FriendMessage:<主人QQ>`
- 提示词要求：结合近期聊天和长期记忆换着主题挑 → 手机 B 站搜前三条 → 挑一条
  看标题/UP/简介/页面数据 → 只按实际看到的内容汇报 → 能拿链接就拿 → 发完用
  `memorize_long_term_memory` 记活动摘要，主人评价等回复后再补
- 已验证 `next_run_time` = 2026-10-20 12:30 UTC（北京时间 20:30）；
  依赖电脑、雷电、PhoneMCP、SSH 隧道和云端 AstrBot 同时在线
- 分享链接缺口：下一步从当前视频页 Intent 的 `aid/bvid` 生成
  `bilibili.com/video/...`，不再依赖剪贴板

## 2026-10-20 · v1.4.6 手机逛 B 站：中文输入、坐标点击、开机自恢复

- B 站 `tv.danmaku.bili` v9.15.0 首启引导已处理（女 / 18-24 / 动漫+知识科普），
  当前停在首页；搜索、前三结果标题/UP 主、分享面板均已人工走通
- Android 14 上 PhoneMCP 自带的 ClipHelper `IClipboard` 旧接口报
  `NoSuchMethodException`，中文输入改走 **ADBKeyboard** IME 广播；新增
  `type_text` 的 ADBKeyboard 分支和 `tap(x,y)` 坐标点击工具，工具总数 16 → 17
- `launch_app` 增加 `B站` / `哔哩哔哩` / `Bilibili` 别名；完整源码补丁
  `deploy/phone_mcp/patches/phone_mcp_local_20261020.patch`
- 新增 `start_phone_service.ps1` / `stop_phone_service.ps1` /
  `phone_service_status.ps1` / `install_phone_autostart.ps1`：幂等启动模拟器、
  PhoneMCP、SSH 隧道和云端代理；无管理员权限时自动退回启动文件夹
- `-RestartBot` 会重启云端 AstrBot 并跑 `heal_ws.py`，解决 PhoneMCP 重启后
  AstrBot 的 MCP SSE 长连接仍是旧会话的问题；隧道脚本保留 3 秒重连循环
- 人格新增【用虚拟手机逛 App】：截图优先、元素树失败时坐标点击、只讲看清的
  内容；活动后按主人反馈用 `memorize_long_term_memory` 记简短摘要。
  LivingMemory `enable_memorize_tool` 已于 2026-10-19 开启（本次核对仍为 true）
- QQ 私聊实测通过（2026-10-20 14:23）：她自己搜“深蓝航天 可回收火箭”，
  前三条结果、选中条的标题/UP 主/播放数据与截图逐项一致；复制链接后读不到
  Android 14 剪贴板，她如实说“链接没拿到”，没有编造

## 2026-10-20 · v1.4.5 快速登录接线：NapCat 被踢后少扫码

- Docker 入口脚本读的是 `ACCOUNT`（`qq --no-sandbox -q $ACCOUNT`），
  原模板写的 `NAPCAT_ACCOUNT` 是无效变量；云端 compose 已改正，并加
  `NAPCAT_QUICK_ACCOUNT`，被踢后 Worker 重启会自动尝试快速登录
- 实测：容器重建后首次仍需扫码（QQ 提示“未找到历史登录记录”，设备指纹
  随容器变化）；扫码后 OneBot11 WS 正常回连 AstrBot。以后改配置优先
  `docker restart` 或 WebUI，别频繁 `docker compose up -d` 重建
- `deploy/README.md` 补快速登录变量名与“重建会丢记录”的坑

## 2026-10-20 · v1.4.4 手机控制接通：PhoneMCP → 云端 AstrBot

- 本地 Windows 雷电 14 模拟器（`720×1280 / 320 dpi / 30 fps`，默认 6 vCPU / 6 GB）
  通过 **PhoneMCP + ADB + MCP** 接入云端 AstrBot，设备 `emulator-5554`
- 官方 `phone-mcp-windows-amd64.exe` 在中文控制台启动横幅 emoji 处崩溃
  （`UnicodeEncodeError: 'gbk' codec can't encode character '✅'`，v0.5.0/v0.3.4
  均复现），改为官方源码运行；`deploy/phone_mcp/patch_phone_mcp_main.py` 在
  `main.py` 入口强制 stdout/stderr 为 UTF-8
- 网络走 **SSH 反向隧道**：本地 `127.0.0.1:8009` → 云端 `127.0.0.1:8009`；
  Windows 脚本带 `ServerAliveInterval` 和断线 3 秒重连。云端
  `phone_mcp_proxy.py` 监听 Docker 网关 `172.18.0.1:8009` 再转发到回环，
  解决“容器里的 127.0.0.1 指容器自身”的问题
- AstrBot `data/mcp_server.json` 配置 SSE 端点 `/Phone`（fastmcp 4.x 实际路径，
  不是 PhoneMCP 打印的 `/Phone/sse`），重启后 16 个工具全部注册
- QQ 实测通过：`list_devices` → `get_current_app` → `get_screenshot` →
  `launch_app(com.android.settings)` → `get_ui_elements`；她准确说出
  “网络和互联网 / 已连接的设备”及副标题，和截图逐字一致
- 新增 `deploy/phone_mcp/`：接线说明、云端代理、源码 UTF-8 补丁、
  PhoneMCP/反向隧道启动脚本、`mcp_server.json` 示例
- 未来任务（定时分享）仍未创建，先完成手动控制验收

## 2026-10-19 · v1.4.3 联网搜索打通：正常聊天 + 主动消息都能查

- AstrBot 网页搜索启用：提供商 `anysearch`，API Key 留空使用匿名每日额度，
  同时打开来源引用（`web_search_link=true`）；原配置备份
  `data/cmd_config.before_websearch_20261019_2315.json`
- 正常聊天实测：会话记录出现 3 次 `web_search_anysearch` 调用，返回官方
  `github.com/AstrBotDevs/AstrBot/releases` 链接，回复只列可确认的 v4.29.0 变更
- 主动消息插件 v1.2.6 补丁：主动消息原本直调 `provider.text_chat()`，不挂工具、
  也没有工具循环。新增 `func_tool` 挂载与最多 3 轮的“执行工具 → 带结果重问”循环
  （补丁文件在 `deploy/patches/proactive_chat/`，升级插件后需重打）
- 主动消息实测：日志出现 2 次 `工具 web_search_anysearch 执行完成`（结果长度
  1105 / 1166 字），重问后发出带新鲜话题的消息
- 主动提示词末尾增加“想聊新鲜话题时可先联网搜索”的软引导，不强制每条都搜；
  最大未回复次数恢复为 `2`，免打扰恢复 `23-8`，测试产生的未回复计数已清零
- `docs/部署指南.md` 新增网页搜索与主动消息联网两节；README 能力清单同步

## 2026-10-19 · v1.4.2 人格 v2.1：允许黏人、撒娇和小委屈

- 人格升级为 **v2.1 黏人修订**（3045 字）：主号私聊里可以更黏人、爱撒娇，
  会想念、轻轻吃醋和闹一点小脾气；朋友与群友仍按各自关系相处
- 明确"被冷落"的表达方式与边界：可以轻轻埋怨（如"你都不理肥鱼了……"），
  但不贬低、威胁、自伤暗示或要求疏远现实朋友；对方解释在忙就顺势软下来
- 新增"隔一阵回来"的口吻示例：先小声嘟囔一句，再开心接话
- 主动消息提示词换新：按未回复次数从轻松搭话过渡到想念/小委屈；
  只使用有依据的聊天内容，只输出消息正文
- 私聊最大未回复次数 `1 → 2`，保留"没等到回复后再撒娇一次"的机会
- 云端 `personas(persona_id=dafeiyu)` 已更新并重启加载；
  旧库备份 `backups/data_v4_before_persona_clingy_20261019.db`
- 仓库 `persona/大肥鱼-人格.md` 与实机同步；部署指南改回"整段粘贴 `---` 后正文"

## 2026-10-19 · v1.4.1 主动消息转低频私聊配方（插件 v1.2.6）

- 云端 `proactive_chat` 切到低频私聊模式：私聊 UMO 仅保留主号
  `qq:FriendMessage:<你的QQ>`，上下文来源 `conversation_history`
- 触发间隔由 `30/600` 分钟收紧为 `120/240` 分钟；最大未回复次数 `4 → 1`
  （发一条没回复就暂停，等用户下次开口再恢复）
- 免打扰时段由 `1-7` 调整为 `23-8`；命中时只跳过并重新排期，不会夜间发送
- 配置已通过插件自带 WebUI API 热更新并落盘，原配置备份在服务器
  `data/config/astrbot_plugin_proactive_chat_config.bak_20261019_lowfreq.json`
- `docs/部署指南.md` 新增《proactive_chat 低频私聊配方》，验证流程改按 2～4 小时观察

## 2026-10-19 · v1.4.0 人格 v2：更稳的角色边界与真实能力

- 人格提示词整体重写为**单块 v2**（2676 字），新增【实际能力与工具】【记忆与话题衔接】
  【身份、群聊与隐私】【输入与静默】等边界，角色口吻不再与工具/协议执行混为一谈
- 明确区分**角色设定与真实信息**：记忆分用户事实 / 角色玩笑 / 模型推测 / 工具结果；
  只有确认持久化成功才说"记住了"，只有工具确认成功才说"已发出"
- 媒体理解只依据实际收到的图片、转写、抽帧回答，不补造未提供的细节；
  识别失败时如实说明缺什么，不硬猜
- 保留 `[NO_REPLY]` 静默协议；移除旧版"草稿本 / 双括号隐藏"机制
- 用户明确要代码、公式、表格时正常给格式；日常聊天仍以 1～3 句口语短句为主
- 导入方式简化为**整段粘贴**（不再拼接多段）；云端 `personas` 已更新
  （`persona_id=dafeiyu`），旧库备份保留在服务器 `backups/`

## 2026-10-18 · v1.3.3 视频识别升级：3～5 分钟（插件 v1.2.0）

- 默认分析前 300 秒：最多 16 个首尾均匀采样点，每 4 帧带时间戳共同理解；
  16 kHz 单声道 WAV 音轨按 60 秒切段，按时间把画面和语音送入原聊天模型
- 默认媒体大小 80 MiB、总处理时限 300 秒、同时处理 1 条媒体、每条最多 2 个工作任务；
  视频下载流式落盘，共享的本地文件同样检查大小；超过 5 分钟会注明截断范围
- 模型调用改为可取消的异步 HTTP；单段失败/总时限到达保留已有结果；
  ffmpeg 在自身超时和外层取消时都会终止、排空管道并回收，随后清理临时目录
- 排队等待设上限；部分识别结果如实注入上下文，相关失败说明不再被嘴硬橡皮擦删除
- 新增本地 HTTP 与真实 ffmpeg 回归测试，覆盖 3/5 分钟末尾、静音短片、截断、
  单段失败、大小限制、超时取消和临时文件清理；模型与 QQ 实际效果待部署验证

## 2026-10-18 · v1.3.2 备份自带 WS 自愈

- `backup.sh` 恢复容器后自动跑 `heal_ws.py`——AstrBot 重启后 NapCat 的 WebSocket
  **不会自愈**（今天实测复现），每晚备份重启后靠这步把连接拉回来
- `deploy/heal_ws.py` 随仓库提供：容器版"关一下再开 websocketClients"，
  不重启 QQ、不扫码；平时发消息没反应时也可手动跑一次

## 2026-10-18 · v1.3.1 审阅修复：橡皮擦不误删 + 部署可复现

外部代码审阅发现的六类问题，逐条修复：

- **嘴硬橡皮擦误删（最要命）**：停用符集补上中文逗号「，」，关键词后不再跨句吞字；
  含「重发 / 再说一遍」等请求词的整条回复**永不误删**；`config.json` 可整体关闭。
  回归用例钉死："我看不清，你能重发一张吗？" 必须原样保留
- **视频失败文案**：不再无条件"你看得很清楚"；解析失败/超时如实降级为"（你没看清）"
- **file:// 路径**：统一 `file_uri_to_path()`（Windows / Linux / http 三态）——
  Linux 下 `file:///tmp/x` 不再被截成相对路径
- **媒体资源硬化**：流式下载限 20MB；ffmpeg 超时强制杀进程并回收；语音临时文件用完即删；
  视频外层超时捕获降级；媒体并发上限 2（参数均可配）
- **表情冷却**：按会话隔离 + 10 分钟过期，不再出现"A 群用过的脸把 B 群也冷却了"
- **部署套件补齐**：`deploy/patches/` 随仓库提供（附来源 / AGPL-3.0 说明）；镜像钉版
  （AstrBot v4.29.0 / NapCat 镜像 v4.18.37）；`backup.sh` 改为"短暂停服 → 临时包 → 成功改名 →
  失败可见"，并把 compose / Dockerfile / patches 纳入备份；面板与 NapCat WebUI 默认绑 127.0.0.1
  （SSH 隧道访问）
- 新增 `tests/test_face_rules.py` 回归测试（10 项全过）

## 2026-10-17 · v1.3.0 云上安家（Docker 部署套件）

- 新增 `deploy/` 套件：Docker Compose 一键编排 AstrBot + NapCat、自定义镜像补依赖
  （edge-tts / imageio-ffmpeg）、两个核心补丁以 **bind-mount** 接入——升级镜像不再丢补丁
- **嵌入上云**：云端不跑 Ollama，改用硅基流动托管的同款 bge-m3（OpenAI 兼容接口）。
  实测旧记忆向量与新嵌入**余弦 0.99994**，长期记忆/知识库**零重嵌入**直接可用；
  附幂等切换脚本 `apply_sf_embedding.py`
- **备份体系**：服务器每日滚动备份（保留 7 份）+ 本地拉取脚本（可配每周计划任务）
- 迁移要点入档：QQ 登录态不可跨平台迁移（需扫码一次）、双登互踢（旧机自启必须停用）、
  数据打包排除 `temp` / `logs` / `*.bak_*`
- 实弹演练：一台 2C4G / Ubuntu 24.04 云服务器完成整站迁移，
  私聊 / 群聊 / 语音 / 表情 / 记忆召回全部验收通过 🎉

## 2026-10-15 · v1.2.8 知识库上线（功能手册 + 热梗词典）

- 新增《知识库笔记》：AstrBot v4.29 知识库的接线机制（全局/会话级绑定、本机 Ollama 嵌入、
  逐消息检索注入）、三步搭法、维护节奏——含"只装愿意当众朗读的公开内容"的设计原则
- 新增《热梗词典（示例）》：游戏圈暗号（kskbl「康神开播了」家族）+ 2025 年度热词 + 长红经典，
  每条带"接法/语气"——知识库不是百科，是**教她怎么接话**
- 《指令手册》同步入库为「大肥鱼手册」：朋友问"怎么点歌/怎么自拍"，她现在能答准了

## 2026-10-15 · v1.2.7 反注入三件套·大白话体质

朋友号连着做了几轮"系统自检/按格式输出"类的注入测试，她真的被半带偏过一回——
回复被套上了程序格式壳（`[{'type': 'text', …}]` 这种符号垃圾）。治本 + 兜底一起上：

- **人格针（治本）**：底线新增「大白话体质」——"那种机器壳子不是你的话，
  你也从来不会那样说话"，让"不发这类东西"成为她自己的信念（已注入 DB）
- **机器兜底（拆壳橡皮擦）**：就算被带偏出壳，插件也会在发送前
  **拆掉壳、把正文救回来**（含多段拼接、句中壳；正常文本零误伤）
- **清残渣**：会话里残留的假"协议/自检"文本整段扫除（14 条，含朋友号两次注入）
- 《踩坑合集》新增 **#21**：注入残渣 × "格式回声"的完整病例与三层解法

## 2026-10-15 · v1.2.6 括号净化与升级手册

- **插件小修**：meta 口癖整句清扫后，配对不上的括号残骸（如结尾孤零零的「）」）
  会被自动补删；配对完整的括号不受影响（需重启 AstrBot 生效）
- 《踩坑合集》新增 **#20**：AstrBot 大版本升级善后三件套——
  `core/data` 被整体替换后如何用启动器的自动快照还原、venv 重建后要补装哪些插件依赖、
  本地补丁的重打清单（浓缩为"升级四步：备份 → 更新 → 还原/重打 → 体检"）

## 2026-10-15 · v1.2.5 连接韧性·全自动抢险

- 《踩坑合集》#18 升级：看门狗已进化为 **v4「全自动抢险」**——
  自动清理 NapCat 进程树（不误伤用户 QQ）→ 自动重启 → 免扫码则全自动满血；
  需扫码则二维码自动上桌 + 桌面通知。附"抢时间以争取快捷登录"的规律备忘

## 2026-10-15 · v1.2.4 生图笔记与插件同步

- **插件代码同步到最新**：
  - 思维链防漏滤镜（EmotionAI 的 `<thought>` 块出门前摘除，文字与语音双通道都干净）
  - 语音开关指令（`/语音开` `/语音关` `/语音状态`，会话级持久化）
- 新增《生图玩法 · 配置笔记》：两条链路分工 / 自拍三件套 / `base_url` 全路径规则 / 调参经验 / 素材授权
- 《踩坑合集》新增 **#19**：第三方生图服务没有 `/images/edits` 的解法 + 参考图路径校验规则

## 2026-10-15 · v1.2.3 指令手册

- 新增《指令手册》速查表：语音开关 / 画图·自拍·视频 / 点歌 / 表情包 / 互动 / 定时服务 / 内置指令，一页全收录
- 新增插件指令：`/语音开` `/语音关` `/语音状态`（会话级语音条开关，持久化）

## 2026-10-15 · v1.2.2 定时服务配方

- README《推荐搭配》：把「未来任务」贴士升级为**照抄即用的定时人设消息配方**——
  每晚 23:30「催睡觉」+ 每天 07:00「叫起床」，任务说明原文全给出

## 2026-10-15 · v1.2.1 连接韧性

深夜抢险沉淀下来的一课：

- 《踩坑合集》新增 **#18**：NapCat 内部"半重启"导致 WebUI 认证损坏（`Not Login`）——
  判据、"安全清理进程树"步骤、整机重启 + 扫码流程全部记录在案
- 看门狗 v3：巡检提速到 **90 秒**；识别出"Not Login 坏状态"时会明确报警
  "API 修不动、需要整机重启"，不再默默重试

> README 无变化——本次为运维知识沉淀，不影响使用方式。

## 2026-10-15 · v1.2 生态篇

从"会聊天的鱼"到"能一起玩的朋友"。

### 📝 文档

- README 新增《推荐搭配》：六个与本项目**零冲突**、实战验证过的插件玩法
  （链接解析 / 点歌 / 戳一戳 / 表情包偷取与生成 / 生图），外加内置「未来任务」的定时人设消息小贴士
- 《踩坑合集》新增 **#17**（插件市场装不上 → `proxy` 前缀加速）；
  补充 **#5**（重启后的连接"空白期"与看门狗加固思路）

> 配套技巧均已在真机验证：六个插件安装、生图链路、群聊全链路——全程畅通。

## 2026-10-14 · v1.1 首版上线

- 核心插件 `astrbot_plugin_face_convert`：表情转换 + 入站翻译（表情/语音/图片/视频）+ 草稿箱 + 三道橡皮擦
- 人格《大肥鱼》、课程记忆模板（"让她自己悟"）
- 《部署指南》《踩坑合集》（1~13 坑）
- 头像素材 12 张（含授权署名）、声音样本与复刻链路说明

## 2026-10-14 · v1.1 当日进化（群聊 + 记忆隔离）

从"会聊天的鱼"到"住进群里的鱼"。

### ✨ 新功能

- **群聊支持**：@她 / 引用她 / 以「大肥鱼」开头喊她都能唤醒；没人叫她时安静旁观
- **身份标记（插件 v1.1.0）**——让她分得清"谁在说话"：
  - 群聊 → 消息带上 `[昵称(QQ号)]`，管理员标「主人」
  - 私聊访客 → `[主人的朋友 昵称(QQ号)]`，她会热情又有分寸（不搬私事）
  - 只喊名字没内容 → 补一个"（喊了你一声）"的回应由头
  - 标记只进她的上下文，**对方看不到一个字**
- **记忆按会话隔离**：livingmemory 切 `session` 作用域——每个私聊、每个群各一册记忆，不同账号互不串账
- 人格新增《群聊守则》《朋友来访》《你的话都是你的》三块

### 🔧 修复

- **语音不再念出 `[旺柴]`**：TTS 合成前过滤表情标记；纯标点（"……"）也不再合成语音
- **"关心变念经"循环**：记忆反思写错的"事实"被当真、被反复追问——根因与解法见《踩坑合集》#16

### 📝 文档

- 新增《导入指南》（人格 / 课程记忆 / 音色，手把手）
- 《踩坑合集》新增 #14（语音念出表情标记）、#15（qwen-audio 的两个源码补丁）、#16（记忆反思会写错事实）
