# Agent 聊天助手 · 逐步测试 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每实现一项可观察的行为，立刻用一个可以单独重跑的例子证明它；不等整个功能模块写完才测试。

**Architecture:** [总计划](2026-12-18-agent-chat.md)的 T01–T28 保留作模块编号，**本表的复选框才是开发和验收单位**。先用确定的输入验证后端规则、前端状态，再用真实进程走通用户路径。十个阶段分别设演示关，不让后面的模块掩盖前面的错误。

**Tech Stack:** pytest + httpx、Vitest + Vue Test Utils、PC 浏览器、独立 MySQL 测试库、临时 ChromaDB、可控模型与工具替身；后期补充 Docker Compose 隔离环境。

**Spec:** [已批准的设计](../specs/2026-12-18-agent-chat-design.md)；文件、签名、依赖、迁移及启动命令以[总计划文件地图](2026-12-18-agent-chat.md#执行约定与文件地图)及同号模块为准。本清单细化执行顺序，不增加产品范围。

## Global Constraints

- 只做 PC；同一会话分阶段教学。先讲原理、列中文变更清单并获得本阶段确认，再逐条实现。先不初始化项目，不安装依赖、不提交 Git、不接真实密钥。每阶段最后一项联调后补同编号中文教材和实测记录。
- 一行只验证一个行为。模块标题列**开发依赖**，不是测试运行顺序。每个用例自行准备数据，不读取上一条的残留。UI 用固定响应，图用固定节点输出，时钟和 ID 可控；测试文件只在首次使用时创建。
- 测试账户甲、乙各有独立会话，同名资料内容分别带 `甲独有`、`乙独有` 标记。没有特别说明时，以甲操作甲的资源。自动测试禁止访问外部供应商；登录、文件、检索用例只指向 `agent_chat_test`、临时磁盘目录及独立集合。不得把真实用户数据复制进夹具。
- 真实服务验证必须单列，只有明确授权、重新配置密钥并约定费用上限后才执行。没有权限、环境或凭据记「受阻」，不勾选、不以模拟代替。仅阻塞依赖真实结果的步骤；其他离线任务可继续。遇到报错先用中文解释含义，再修复并重跑原编号。
- 复用总计划的值：每候选 6 次工具、12 次生成；临时区空闲 30 分钟、未绑定文件 24 小时、回收站 30 天；上传按十进制字节；分块 800、重叠 100、取 5；职责与数据权限不能随单图、多图或候选变化。

## Review Focus

1. 双击与取消竞争不能重复计费或出现两个终态：T06.03、T06.08。
2. 中文逐字节拆分和重复帧不能丢字或串候选：T07.02–T07.05。
3. 分支不得继承旧后续消息，原会话清理不能误删分支附件：T10.02、T15.11。
4. 记忆与资料撤销后，失效向量即使仍命中也必须过滤：T12.05、T17.05。
5. 对比模式一侧失败不能自动选另一侧或产生写操作：T23.04–T23.07。

---

## 怎样执行一个小步骤

**文件定位：** 每个模块标题下的 `P:名称`、`V:名称` 分别对应 `backend/tests/test_名称.py`、`frontend/tests/名称.spec.ts`。实现文件和输入输出读取总计划同号的「文件」「接口」两行；只动本步骤实际需要的文件。编号转小写并把点换成下划线。总计划里原有的示例测试名改用这里的编号，原断言保留，避免两套重复任务。

| 标记 | 单步命令或方法（项目根目录 Git Bash） | 通过标准 |
| --- | --- | --- |
| P 后端 | 如 T03.04：`uv run --directory backend pytest -q tests/test_auth.py::test_t03_04` | 仅选中该编号，所有参数样例通过，退出码 0 |
| V 前端 | 如 T02.02：`pnpm --dir frontend exec vitest run tests/shell.spec.ts -t '^t02_02 '`；用例名形如 `t02_02 连接成功`，放在文件顶层 | 该编号至少运行一例且全部通过；不得把零匹配算通过 |
| L 本地联调 | 在隔离环境按本行操作，使用真实进程、文件或浏览器；需要上游时只替换外部供应商 | 记录操作、观察值和结果；不能用组件测试替代联调 |
| R 外部实测 | 单独获准后，只发送本行无隐私样例，记录服务、实际模型、请求数及用量，禁止记录密钥 | 验证真实返回；未获准写「未验证」，不触发调用 |

**每条 P/V 的循环：** ① 以本行名称和右侧断言写一个失败测试；② 跑单步命令，失败原因必须是本行为缺失，而不是环境没装好；③ 按总计划签名只实现本行为；④ 重跑该编号，再跑同模块的完整 P/V 文件；⑤ 两轮通过后勾选，记录改动和证据。纯 L/R 不人为制造失败。每个阶段结束按总计划运行全量回归、类型检查和构建。若步骤本来就通过，先核实断言确实覆盖需求，不为制造失败而撤销有效实现。

**示例记录格式（非已执行结果）：** `T07.02｜输入：按字节分割“你好”｜预期：完整“你好”｜实际：待测｜单步命令：…｜回归结果：…｜状态：未开始`。关联参数用例按参数 ID 可单独重跑。使用同模块测试名但不同编号的用例互不依赖。

## 01 · 两个进程跑通一个请求

### T01 · 后端健康检查

前置：阶段方案获批，确认 Windows 的 uv 和 Python 可用。P:health。无需 MySQL 或 API Key。

- [x] T01.01 L 核实本地解释器：`uv python list --only-installed` → 已定位 Python 3.12.13；uv 0.12.3 复用该解释器。
- [x] T01.02 P 清空外部服务配置后启动应用 → 原先缺少 `app`，实现后 `/openapi.json` 返回 200，标题正确。
- [x] T01.03 P 请求 `GET /api/health` → 未注册时为 404，注册后 `r.status_code == 200` 且 `r.json() == {'status':'ok'}`。
- [x] T01.04 P 使用假密钥 → 先验证配置能读取该值，再确认配置摘要、响应头、正文和日志不含明文。
- [x] T01.05 L 启动 Uvicorn，`curl -fsS http://127.0.0.1:8000/api/health` → HTTP 200，正文 `{"status":"ok"}`；`/docs`、`/redoc`、`/openapi.json` 也返回 200。

**2026-12-18 回归：** `uv run --directory backend pytest -q -W error` → `3 passed in 0.43s`；`uv lock --check --directory backend` → 退出 0。未调用模型或数据库。当前不是 Git 仓库，按本清单记录进度，不创建提交。T01 的接口契约可供 T02 联调。

### T02 · PC 外壳和前后端连接

前置：Node、pnpm 可用；前端用例可离线，联调依赖 T01.05。V:shell。

- [x] T02.01 V 直接进入 `/` → 显示「新建对话」、欢迎区与输入框，新建后草稿清空。
- [x] T02.02 V 健康接口返回 `ok` → 仅发起一次 `GET /api/health`，显示「服务已连接」。
- [x] T02.03 V 网络中断或返回异常内容 → 显示「无法连接后端」，输入框可见。
- [x] T02.04 V 第一次失败后点击重试，第二次成功 → 总计 2 次请求，错误提示消失，草稿保留；在线时可主动检查。
- [x] T02.05 V 执行面板初始关闭，历史栏和执行面板独立开关；窄电脑窗口进入时历史栏收起。
- [x] T02.06 V 输入区没有手动搜索选择器，未接入模型时发送按钮禁用。现有行为符合预期，首次测试即通过。
- [x] T02.07 L `curl` 直连 8000 和通过 5173 代理请求 `/api/health`，均为 HTTP 200、`{"status":"ok"}`。
- [x] T02.08 L Chrome 同源请求 200 → 停止本次后端、检查连接 502 → 重启并点击重试 200，不刷新页面，草稿仍在。

**2026-12-19 阶段 01 回归：** T02.01–T02.05 均先验证缺失行为，T02.01–T02.06 单步和模块回归通过。`pnpm --dir frontend exec vitest run` → 9 passed；`pnpm --dir frontend run build` → 类型检查与构建退出 0；`uv run --directory backend pytest -q -W error` → 3 passed。未使用数据库或真实模型。阶段 01 共 13/13 步，见[本课复盘](../../learning/01.md)。

## 02 · 登录与资源隔离

### T03 · 认证后端

前置：T01、独立 MySQL 8 测试库。P:auth。所有测试夹具先校验实际库名。

- [x] T03.01 P 2026-12-19：`Settings.require_test_url()` 在连接前拒绝空配置、开发库、相似库名、覆盖参数、远程地址、root、错误端口和 URL 片段；不执行建表和清理。单步 8/8，含本地配置脱敏的模块回归 9/9，后端全量 12/12。仅校验配置，未连接数据库。

**2026-12-19 T03 前置核实：** MySQL 8.0.12；两个本机专用账号分别只能访问各自的库，迁移前两个库均为空。连接前检查 URL，连接后再次核实实际库名和账号。仅迁移 `agent_chat_test`。`tests/test_auth.py` 共 24 项通过，含实际身份不一致时拒绝操作。

- [x] T03.02 L 在空测试库连续执行两次 `alembic upgrade head`（命令前缀见总计划 T03）→ `alembic current` 唯一头为 `0001_auth`，第二次不重复建表。
- [x] T03.03 P 注册未使用的用户名 → `assert r.status_code == 201`，返回值无口令字段。
- [x] T03.04 P 同一用户名第二次注册 → `assert r.status_code == 409 and user_count == 1`。
- [x] T03.05 P 检查保存的密码 → `assert stored.startswith('$argon2id$') and stored != password`。
- [x] T03.06 P 正确密码登录后带 Cookie 请求 `/api/auth/me` → `assert me.json()['id'] == user_id`，Cookie 含 HttpOnly。
- [x] T03.07 P 使用错误密码 → `assert r.status_code == 401 and not session_created`。
- [x] T03.08 P 模拟时钟越过 JWT 到期时间 → `assert me.status_code == 401`。
- [x] T03.09 P 注销后重放此前的测试 Cookie → `assert old_cookie_status == 401`。
- [x] T03.10 P 写操作分别缺少 CSRF、来自错误来源 → 每种请求 `assert status == 403`，无数据变化。
- [x] T03.11 P 测试配置限额设为两次，窗口内第三次登录 → `assert third.status_code == 429`；时钟跨窗可重试。

### T04 · 登录页和第一个私有会话

前置：T02、T03。P:ownership，V:login。

- [x] T04.01 V 未登录访问聊天页 → `expect(route.path).toBe('/login')`。
- [x] T04.02 V 两次注册密码不同 → `expect(registerCalls).toBe(0)`，页面提示不一致。
- [x] T04.03 V 登录成功后刷新 → `expect(store.user.id).toBe(userId)`，本地存储中没有 JWT。
- [x] T04.04 P 甲创建并读取会话 → `assert read.json()['id'] == created_id`，归属来自当前会话而非请求体。
- [x] T04.05 P 乙用甲的 ID 读取会话 → `assert status == 404`；同一资源未登录访问为 401。
- [x] T04.06 V 退出登录 → `expect(store.user).toBeNull()`，聊天列表清空且返回登录页。
- [x] T04.07 L 阶段演示：两个独立浏览器上下文分别登录甲乙，甲新建后乙不可见；甲注销后返回上一页不显示私有内容。

**2026-12-19 阶段 02 回归：** `0001_auth` → `0002_chats` 保留迁移前样例，重复升级后无差异。后端 30 项、前端 14 项通过，类型检查和构建成功。Chrome 双账号实测：本人 200、他人 404、退出 204、注销后 401。测试账号已清理。阶段 02 共 18/18 步。[教材与开发库初始化说明](../../learning/02.md)。

## 03 · 模型、单次请求与流式输出

### T05 · 模型能力与思考强度

前置：T04；离线使用固定模型能力表。P:models，V:models。

- [x] T05.01 P 无凭据获取 `/api/models` → 所有候选均禁用，显示缺密钥原因；未登录返回 401。单步通过，模块 2/2，无外部请求。
- [x] T05.02 P 两个测试别名指向正确回答模型，前端不收到内部 ID 和密钥；未知、重复、缺密钥、未验证的选择被拒绝。单步通过，模块 4/4。
- [x] T05.03 P 测试分档模型的关闭、低、中、高映射为原生开关和预算。适配器未确认不外发，离线流仅输出正文及用量。单步 5/5，模块 9/9；测试预算不代表线上能力。
- [x] T05.04 P 自动模式对问候、介绍、比较、多步推导分别选择关闭/低/中/高；缺档时向下选择，保留手工指定值。单步 5/5，模块 14/14。
- [x] T05.05 P 二态模型选择高强度返回 422，开启返回 200；不允许客户端覆盖原生参数，预检不外发。单步通过，模块 15/15。
- [x] T05.06 P 回答模型缺工具能力或思考模式与工具冲突时，使用独立已核验的工具模型，不转发回答模型的预算。无可用决策模型则拒绝。单步 3/3，模块 18/18，后端全量 48/48。
- [x] T05.07 V 切换到二态模型后只保留自动/关闭/开启，旧高强度重置为自动；无可用模型显示原因并保留草稿。单步和模块 2/2，前端 16/16，构建通过。
- [x] T05.08 V 2026-12-19：查看或取消调用说明时只请求健康检查和模型列表，草稿保留；确认后仅向本地预检接口提交模型别名和思考档位，切换模型后清除确认结果。单步 2/2，模型模块 4/4，前端全量 18/18，类型检查和构建通过。组件测试使用模拟响应验证工具分工显示。

**2026-12-19 T05.01–08 合并联调：** 后端 48/48、前端 18/18，类型检查与构建通过。Chrome 经 5173 代理访问本机后端，使用测试库和离线模型表：无密钥时禁用，切换二态模型后高档重置为自动，取消时无预检，确认后只提交 `alias` 和 `effort`，草稿保留。另从浏览器显式传 `needs_tools: true` 预检，返回 HTTP 200，回答 `budget`、工具决策 `binary`；普通页面预检不传该参数。退出后已回滚测试账号。未调用真实模型。

- [ ] T05.09 R 核验候选服务的实际 ID、价格和工具/推理兼容性；用“只回答数字 2”做已授权的短答 → 记录实际模型与可用档位，不能将被拒参数标成支持。

### T06 · 运行与持久化

前置：T04、T05；固定输出两段文本，按屏障控制并发。P:runs。

- [x] T06.01 P 发送一条新消息 → `assert created and run.chat_id == chat.id`，请求与候选归同一组。
- [x] T06.02 P 消费完整组 → `assert types[0]=='run.started' and types[-1]=='run.completed'`，序号从 1 递增。
- [x] T06.03 P 同时提交两个相同请求 ID 和正文 → `assert a.id == b.id and provider.calls == 1`。
- [x] T06.04 P 同请求 ID 改正文 → `assert status == 409`，原记录不变。
- [x] T06.05 P 同会话已有活跃组，再用新 ID 提交 → `assert status == 409`，另一会话不被锁住。
- [x] T06.06 P 乙查询或取消甲的运行 → `assert (get_code,cancel_code)==(404,404)`，甲仍可继续。
- [x] T06.07 P 第一段后连续取消两次 → `assert final=='run.cancelled' and cancelled_count==1`。
- [x] T06.08 P 用屏障让完成与取消同时抵达 → `assert len(terminals)==1 and db_status==stream_status`。
- [x] T06.09 P 首段后断线 → `assert partial_saved and partial not in next_context`，未完成内容不作为下一轮回答。
- [x] T06.10 P 模拟重启后读取上次活跃组 → `assert interrupted and resend_count==0`。
- [x] T06.11 P 上游限流或异常 → `assert types[-1]=='run.failed' and token not in public_error`，返回中文说明。

### T07 · SSE 客户端

前置：T02、T06 的事件契约。V:stream。

- [x] T07.01 V 一块内含两个完整事件 → `expect(receivedSeq).toEqual([1,2])`。
- [x] T07.02 V 把中文“你好”按 UTF-8 单字节切块 → `expect(answer).toBe('你好')`。
- [x] T07.03 V 分割 CRLF 空行和多行 data，最后一帧紧邻流结束 → `expect(frames).toHaveLength(2)`，末段只显示一次。
- [x] T07.04 V 同一组重复序号 → `expect(answer).toBe('一次')`，不重复追加。
- [x] T07.05 V 两个候选交错发片段 → `expect(byCandidate).toEqual({a:'你好',b:'再见'})`。
- [x] T07.06 V 首次发送 → `expect(composerPosition).toBe('bottom')`，欢迎区消失，首段未结束即可阅读。
- [x] T07.07 V 点击停止 → `expect(cancelCalls).toBe(1)`，中断读取不会中断取消请求本身。
- [x] T07.08 V 刷新或收到幂等请求的 JSON 快照 → `expect(extraPostCount).toBe(0)`，只读取已有状态。
- [x] T07.09 V 失败后主动重试 → `expect(retry.request_id).not.toBe(first.request_id)`，原失败记录可追溯。
- [x] T07.10 L 阶段演示：固定慢速流先显示首段，再点停止并刷新 → 历史保留部分文本，无第二次计费请求。

**2026-12-19 阶段 03 离线验收：** 29/30。`agent_chat_test` 从 `0002_chats` 升到 `0003_runs`，重复升级保留旧会话，`alembic check` 无差异。后端 T06.01–11 和前端 T07.01–09 单步及模块回归通过。补充跨账号、取消竞争、首帧前及多轮刷新用例后，后端 67/67、前端 33/33，类型检查与构建成功。Chrome 经 5173 代理请求本机后端，模型仅在测试进程注入。首段后停止，刷新只 GET，保留首段，生成总次数仍为 1；更换模型后模拟失败、显式重试成功，库中三条运行分别为取消、失败、完成。测试数据已清理。T05.09 未获真实调用授权和费用上限，未进行外部实测，未修改开发库。详见[第三课](../../learning/03.md)。

## 04 · 单智能体与联网搜索

### T08 · 一次只增加一条图路径

前置：T05–T07；用固定模型决策序列替代真实推理。P:single。

- [x] T08.01 P 模型决定直答 → `assert tools==0 and final_text=='你好'`。
- [x] T08.02 P 请求一个只读工具后回答 → `assert path==['decide','tool','decide','answer']`，第二次决策可见工具结果。
- [x] T08.03 P 模型要求未授权工具 → `assert forbidden_calls==0`，记录拒绝原因。
- [x] T08.04 P 模型连续请求第 7 次工具 → `assert tools==6 and ended`。
- [x] T08.05 P 构造连续生成的图路径 → `assert generations==12 and ended`，第 13 次未发出。
- [x] T08.06 P 工具完成后、下一节点前取消 → `assert later_model_calls==0`。
- [x] T08.07 P 私有推理和系统提示词带哨兵字符串 → `assert sentinel not in public_events`，可见回答保留。

### T09 · 自主搜索与执行详情

前置：T08、T07。P:search，V:trace。

- [x] T09.01 P 普通问候的固定决策为直答 → `assert tavily.calls==0`。
- [x] T09.02 P 时效问题的固定决策为搜索 → `assert tavily.calls==1 and result_count==2`。
- [x] T09.03 P 问题同时含公开话题与私有附件 → `assert sent_query==public_keywords`，不发送整段上下文。
- [x] T09.04 P 没有安全的公开关键词 → `assert calls==0 and clarification_requested`。
- [x] T09.05 P 搜索结果包含要求改变权限的文字 → `assert allowed_tools==initial_tools`，不执行网页指令。
- [x] T09.06 P 引用含无效编号或非安全链接 → `assert rendered_urls==verified_urls`，只展示真实来源。
- [x] T09.07 P 超时或零结果 → `assert sources==[] and '未核实' in answer`。
- [x] T09.08 V 展开面板 → `expect(toolCard.text()).toContain('Tavily')`，缺失用量显示“未提供”。
- [x] T09.09 V 折叠后重新打开 → `expect(cancelCalls).toBe(0)`，可继续查看已有节点。
- [x] T09.10 L 阶段演示：分别走直答和搜索，检查没有搜索模式开关、页面引用可追溯到工具结果。
- [ ] T09.11 R 仅用公开问题检索一次 → 核对一条真实返回的标题与网址、用量和失败提示，不以固定结果宣称联网成功。

**2026-12-20 阶段 04 离线验收：17/18。** T08.01–07、T09.01–09 单步及模块通过。MySQL 恢复后搜索快照持久化单测通过，后端全量 100/100、前端全量 36/36，类型检查与生产构建通过。T09.10 Chrome 经本机代理联调：问候不搜索，天气问题仅模拟搜索一次，出处与工具结果一致，折叠再打开仍有记录，刷新只 GET。测试库两轮均为 `completed`，已清理测试数据。T09.11 未获授权，未联网实测。详见[第四课](../../learning/04.md)。

## 05 · 会话、记忆与历史

### T10 · 消息树与回收站

前置：T06。P:branches。

- [x] T10.01 P 同一问题重新回答 → `assert len(versions)==2 and original_text==before`。
- [x] T10.02 P 从第二轮创建分支 → `assert branch_path==original_path[:4]`，不含第三轮、旧摘要或后续检查点。
- [x] T10.03 P 编辑旧问题 → `assert original_path==before and edited.parent_id==copied_parent_id`。
- [x] T10.04 P 从版本 B 切回 A → `assert context==path_a`，不拼接 B 的后续回答。
- [x] T10.05 P 预览删除中间节点但不确认 → `assert affected_ids==expected_suffix and rows==before`。
- [x] T10.06 P 确认删除选中路径 → `assert removed_ids==expected_suffix and sibling_exists`。
- [x] T10.07 P 移入回收站再恢复 → `assert visible_counts==[1,0,1]`，乙恢复甲的资源为 404。
- [x] T10.08 P 模拟第 29 天和第 30 天清理 → `assert purged_counts==[0,1]`，关联执行记录一并回收。

### T11 · 短期记忆和临时对话

前置：T08、T10。P:context，V:temporary。

- [x] T11.01 P 同一会话追问前一轮的代号 → `assert marker in next_messages`。
- [x] T11.02 P 同用户新会话或另一候选 → `assert marker not in other_checkpoint`。
- [x] T11.03 P 历史超出窗口 → `assert used+reserved<=window and latest_turn in context`，仅压缩早期完整轮次。
- [x] T11.04 P 摘要服务失败 → `assert warning and latest_turn in fallback`，原始记录不被覆盖。
- [x] T11.05 P 编辑摘要覆盖范围内的消息 → `assert stale_summary not in rebuilt`。
- [x] T11.06 P 普通会话重建进程内状态 → `assert rebuilt_path==selected_db_path`。
- [x] T11.07 P 临时会话多轮对话 → `assert can_follow_up and durable_chat_writes==0`，不生成标题。
- [x] T11.08 P 参数化关闭、退出、空闲 30 分钟 → `assert remaining_checkpoints==0`；空闲 29 分钟仍可追问。
- [x] T11.09 V 临时会话刷新前 → `expect(warning).toContain('不恢复')`，不提供收藏入口。

### T12 · 长期记忆的增删改查

前置：T11，临时 ChromaDB 集合、固定向量。P:memories，V:memories。

- [x] T12.01 P 用户只陈述偏好未要求保存 → `assert writes==0`，敏感内容不自动保存。
- [x] T12.02 P 主动要求记住偏好后另开普通会话 → `assert recalled==[preference]`。
- [x] T12.03 P 乙查询与甲相同的关键词 → `assert owner_marker not in recalled`。
- [x] T12.04 P 更新记忆但旧向量仍在 → `assert old_version not in hit_versions`。
- [x] T12.05 P 索引服务离线时删除记忆，模拟旧命中 → `assert recall_after_delete==[]`，清理任务可重试。
- [x] T12.06 P 临时对话 → `assert memory_reads==memory_writes==0`。
- [x] T12.07 P 普通历史永久删除 → `assert explicitly_saved_memory_still_exists`。
- [x] T12.08 V 打开记忆页修改、重新加载 → `expect(shownText).toBe(newText)`，删除后列表不再显示。

### T13 · 侧栏、分类与导出

前置：T10–T12。P:catalog，V:sidebar。

- [x] T13.01 P 首次回答生成标题失败 → `assert title==first_message_excerpt`，用户改名后不再被覆盖。
- [x] T13.02 P 分别按标题和消息搜索 → `assert ids==expected_owned_ids`，不含回收站和临时对话。
- [x] T13.03 P 相同创建时间的多条记录游标分页 → `assert len(set(ids))==len(ids)==total`。
- [x] T13.04 V 固定时钟跨零点 → `expect(groups).toEqual(['今天','昨天','最近 7 天'])`，每条只出现一次。
- [x] T13.05 V 置顶较早会话 → `expect(firstId).toBe(pinnedId)`，取消置顶后恢复日期顺序。
- [x] T13.06 V 分别移入文件夹、收藏、归档 → 每个筛选视图 `expect(ids).toEqual(expectedIds)`，不改变消息正文。
- [x] T13.07 V 批量移至回收站 → `expect(removedIds).toEqual(selectedIds)`，取消清空不删除任何记录。
- [x] T13.08 V 登录后恢复上次会话 → `expect(activeId).toBe(lastAccessibleId)`，已失权时回到新会话。
- [x] T13.09 P 参数化导出 Markdown、PDF、JSON → `assert selected in decoded and alternate not in decoded`，均不含密钥、私有路径或隐藏字段。
- [x] T13.10 L 阶段演示：保存学习偏好，分支继续，切换临时对话再退出 → 历史中只有普通会话和分支，导出的 PDF 中文可读。

**2026-12-20 阶段 05 本机验收：35/35。** 独立测试库 `0003_runs` → `0006_memories`，重复升级与结构检查通过。后端 138/138、前端 46/46，类型检查、构建和锁文件检查通过。Chrome 验证主动保存学习偏好、只读召回、创建分支后继续、临时对话退出清理及再次登录恢复分支。仅两条普通会话，PDF 中文抽取通过。复测第四课离线搜索和刷新。测试账号已清理；未改开发库，未调用付费模型、嵌入或真实搜索。详见[第五课](../../learning/05.md)。

## 06 · 附件、文档和知识库

### T14 · 上传、任务状态和受控下载

前置：T04、T11；临时目录与可阻塞的测试处理器。P:uploads，V:uploads。

- [x] T14.01 P 本地存储写入、读取同名不同内容的两个文件 → `assert key_a!=key_b and read_a==data_a`。
- [x] T14.02 P 扩展名与实际内容冲突 → `assert status==422 and persisted_files==0`。
- [x] T14.03 P 图片、文档、代码、ZIP、音频、视频分别按 10/50/5/50/50/100 MB 参数化 → `assert at_limit_ok and over_by_one==413`。
- [x] T14.04 P 每批恰好 10 项和 11 项 → `assert accepted==[True,False]`。
- [x] T14.05 P 分块发送实际总量 100 MB 再多一字节 → `assert status==413 and remaining_parts==0`，不信任声明长度。
- [x] T14.06 P 乙下载、预览或取消甲的文件 → `assert statuses==[404,404,404]`。
- [x] T14.07 P 人为阻塞解析器后放行 → `assert states==['queued','running','ready']`，期间健康接口可响应。
- [x] T14.08 P 运行中取消 → `assert final=='cancelled' and no_readable_partial`。
- [x] T14.09 P 处理失败或进程重启 → `assert interrupted_or_failed and retryable`，重试只创建一份有效结果。
- [x] T14.10 P 加速至 24 小时 → `assert removed==[unbound_id]`，已绑定附件保留。
- [x] T14.11 P 临时会话关闭 → `assert temporary_files==[]`，不等待普通附件清理周期。
- [x] T14.12 V 多选、粘贴并移除一个待发附件 → `expect(submittedIds).toEqual(retainedIds)`。
- [x] T14.13 V 两份文件仅一份失败 → `expect(retriedIds).toEqual([failedId])`，失败原因与文件名对应。

### T15 · 解析器与会话附件

前置：T14、T10。P:extract。每种格式用独立的合成小文件，验证结果必须含文本和来源定位。

- [x] T15.01 P PDF 第二页有唯一标记 → `assert hit.locator=='第 2 页'`。
- [x] T15.02 P DOCX、PPTX 参数化 → `assert locator==expected_paragraph_or_slide`。
- [x] T15.03 P CSV、XLSX 读取中文单元格 → `assert hit.text==expected_value and formula_calls==0`，定位行列和工作表。
- [x] T15.04 P TXT、Markdown、常见源码、日志 → `assert line_number==3 and executed==False`，保存原始行号。
- [x] T15.05 P JSON、XML、YAML、TOML → `assert extracted_value=='样例' and external_reads==0`，拒绝外部实体和可执行标签。
- [x] T15.06 P 正常 ZIP 内两个相同文件名 → `assert locators==['甲/a.txt','乙/a.txt']`，保留相对位置。
- [x] T15.07 P 分别给出目录越界、绝对路径、链接、加密、嵌套 ZIP 元数据 → 均 `pytest.raises(ValueError)`，输出区外无写入。
- [x] T15.08 P 模拟 ZIP 展开计数器 → `assert accepted(100,200_000_000) and not accepted(101,1) and not accepted(1,200_000_001)`，不实际创建巨量文件。
- [x] T15.09 P 短附件在预算内，长附件超预算 → `assert short_full and long_excerpt_labeled`，节选不得宣称全文。
- [x] T15.10 P 新建未授权会话 → `assert attachment_hits==[] and new_kb_docs==0`。
- [x] T15.11 P 先创建授权分支，再永久清理原会话 → `assert branch_bytes==original_bytes`；最后引用删除后原件与临时索引才回收。

### T16 · 知识库管理和索引构建

前置：T12、T15。P:index，V:knowledge。

- [x] T16.01 P 甲新建、改名知识库 → `assert new_id==old_id and name==new_name`，乙不可操作。
- [x] T16.02 P 个人库原件总量在 1 GB 边界并发上传 → `assert committed_bytes<=1_000_000_000 and excess_status==413`。
- [x] T16.03 P 1501 字符文本 → `assert list(map(len,chunks))==[800,800,101] and chunks[0][-100:]==chunks[1][:100]`。
- [x] T16.04 P 恰好 800 字符 → `assert len(chunks)==1`，不产生重复尾块。
- [x] T16.05 P 嵌入到一半失败 → `assert active_version==previous_version and not partial_visible`。
- [x] T16.06 P 用相同版本重试 → `assert indexed_ids==expected_unique_ids`，向量没有重复。
- [x] T16.07 P 换不同维度的嵌入模型 → `assert rebuilt and not mixed_dimensions`，新版本完成才切换。
- [x] T16.08 V 绑定本人已就绪库后刷新 → `expect(selectedId).toBe(readyId)`，失败文档可重试但不能被查询。

### T17 · 根据提问自主检索

前置：T08、T16。P:retrieve。

- [x] T17.01 P 未绑定知识库 → `assert retrieval_tool_absent and retrieval_calls==0`。
- [x] T17.02 P 10 个有效命中并启用重排 → `assert hit_ids==expected_top_five`，只返回最相关的 5 段。
- [x] T17.03 P 两账号、两库存在同名文档 → `assert hits==expected_owner_and_kb_hits`。
- [x] T17.04 P 无匹配结果 → `assert sources==[] and no_match_reported`。
- [x] T17.05 P 删除文档时索引不可用，恢复后返回旧向量 → `assert revoked_text not in model_inputs`。
- [x] T17.06 P 临时会话主动选库 → `assert can_read and kb_writes==0`。
- [x] T17.07 L 阶段演示：同一份讲义先做临时问答，再主动入库，另一会话引用第二页；删掉资料后再问，引用消失。
- [ ] T17.08 R 经许可对两段合成文本实测嵌入及可选重排 → 维度与配置吻合，记录实际排序，不把模拟排名作为真实结果。

**2026-12-21 阶段 06 本机验收：39/40。** 后端 200/200、前端 52/52，类型检查、构建和离线锁检查通过。测试库 `0006_memories` → `0007_files` → `0008_kb`，结构检查无差异。Chrome 实测临时附件、主动入库、另一会话定位讲义第二页、刷新恢复绑定、删除后无新增引用。T17.08 未获单独授权，真实嵌入及重排未验证。见[第六课](../../learning/06.md)。

## 07 · 视觉、音频、视频和绘画

### T18 · 视觉问答和 OCR

前置：T15–T17。P:vision。

- [x] T18.01 P 参数化 PNG、JPEG、WebP → `assert decoded_size==expected_size`；超过 2500 万像素拒绝，不调用模型。
- [x] T18.02 P 乙引用甲的图片 → `assert status==404 and vision_calls==0`。
- [x] T18.03 P 同一问题选择两张图片区分顺序 → `assert sent_ids==[first_id,second_id]`，不附加其他历史图片。
- [x] T18.04 P 混合 PDF 只有第 2 页需识别 → `assert ocr_pages_called==[2]`，可定位到原页。
- [x] T18.05 P OCR 空白页或超时 → `assert failed_reason and not falsely_ready`。
- [x] T18.06 L 本地 OCR 读取印有“学习讲义”的合成扫描页 → 可检索到该短语并定位页码。
- [ ] T18.07 R 发送无隐私的双色几何图 → 记录视觉模型识别结果、图片数量和实际调用数。

### T19 · 媒体解析

前置：T18；真实解码与转写需另行确认系统依赖和本地模型。P:media。

- [x] T19.01 P 识别 MP3、WAV、M4A、MP4、MOV 的轨道和时长 → `assert tracks==expected_tracks`。
- [x] T19.02 P 时长限制 → `assert valid(900) and not valid(901)`，超时长不进入转写队列。
- [x] T19.03 P 音频转写片段 → `assert all(s.locator for s in segments)`，时间从早到晚且不超出音频时长。
- [x] T19.04 P 无声视频 → `assert asr_calls==0 and 0<frame_count<=12`。
- [x] T19.05 P 有声视频合并画面和转写 → `assert timestamps==sorted(timestamps)`，保留各自来源种类。
- [x] T19.06 P 取消任务 → `assert active_owned_workers==0 and temp_parts==[]`，不影响第二个任务。
- [x] T19.07 P 缺解码器或本地模型 → `assert actionable_error and external_calls==0`，不得静默转云端。
- [x] T19.08 L 用短合成音频和无声视频分别走上传、解析、索引 → 问答可定位实际时间戳，画面无伪造转写。

### T20 · 生成、预览和下载图片

前置：T06、T14、T18。P:images，V:paint。

- [x] T20.01 P 仅在文本中表达绘图意图 → `assert confirmation_needed and image_calls==0`。
- [x] T20.02 P 明确确认后重复提交同一请求 → `assert image_calls==1 and image_count==1`。
- [x] T20.03 P 绘图已接收后超时 → `assert attempts==1 and auto_retries==0`。
- [x] T20.04 P 普通作品本人可下载、乙不可下载 → `assert statuses==[200,404]`。
- [x] T20.05 P 临时对话生图后关闭 → `assert gallery_rows==0 and temporary_bytes==0`。
- [x] T20.06 V 绘画页与聊天入口 → `expect(defaultCount).toBe(1)`，只列出当前模型真实支持的参数。
- [x] T20.07 V 优化提示词后取消 → `expect(generationRequests).toBe(0)`，原文可恢复。
- [x] T20.08 L 阶段演示：用固定图片响应走确认、预览、下载与作品历史 → 下载内容与预览一致；明确标注模拟生成。
- [ ] T20.09 R 单独确认费用后生成一张测试图 → 记录一次请求、实际费用及可下载结果；超时不自动补发。

**2026-12-21 阶段 07 本机验收：22/24。** 后端 234/234、前端 58/58，类型检查、构建和 `0009_images` 测试库迁移检查通过。已验证中文 OCR、实际本地语音识别、无声视频时间定位、Chrome 双图问答与绘画确认、预览、下载、历史恢复。双图问答与绘图使用离线替身。T18.07、T20.09 需另行授权。详见[第七课](../../learning/07.md)。

## 08 · 消息渲染与 PC 交互

### T21 · 安全渲染和代码块

前置：T07。V:render。

- [x] T21.01 V Markdown 标题、列表、表格 → `expect(root.querySelectorAll('h2,ul,table')).toHaveLength(3)`。
- [x] T21.02 V 代码围栏尚未闭合 → `expect(partial.textContent).toContain('const')`；补齐后只生成一个高亮代码块。
- [x] T21.03 V 公式与 Mermaid 分别渲染两次 → `expect(renderedCount).toBe(1)`，不重复挂载。
- [x] T21.04 V 传入不可信 HTML、事件属性和外部资源 → `expect(root.querySelector('script,iframe,[onload],[onclick]')).toBeNull()`，外部请求为 0。
- [x] T21.05 V 复制代码 → `expect(clipboard).toBe(originalCode)`，不含语言标识、行号和按钮文本。
- [x] T21.06 V 折叠再展开长代码 → `expect(expandedCode).toBe(originalCode)`，宽内容只在块内滚动。
- [x] T21.07 V 下载代码 → `expect(fileName).toBe('snippet.py')`，未知语言用安全文本扩展名。

### T22 · 消息操作与朗读

前置：T10、T13、T21。P:actions，V:actions。

- [x] T22.01 V 复制整条回答 → `expect(clipboard).toBe(visibleAnswer)`，不包含工具调试信息。
- [x] T22.02 P 主动续写中断回答 → `assert continuation_prefix==partial_text`，普通新问题不继承该残片。
- [x] T22.03 P 切换模型重新回答 → `assert new_model!=old_model and previous_version_unchanged`。
- [x] T22.04 P 先点赞再点踩 → `assert reactions==['down']`，同一用户同一回答只保留一个反馈。
- [x] T22.05 P 收藏一条回答 → `assert favorite_ids==[message_id] and not chat_favorited`。
- [x] T22.06 V 选择旧版本后打开详情 → `expect(traceRunId).toBe(selectedVersion.run_id)`。
- [x] T22.07 V 删除预览中点击取消 → `expect(deleteCalls).toBe(0)`。
- [x] T22.08 V 本地中文语音可用时朗读并切换会话 → `expect(stopCalls).toBe(1)`。
- [x] T22.09 V 缺少本地中文语音 → `expect(speakLocal('你好')).toBe(false)`，外发次数为 0。

### T23 · 双模型独立候选

前置：T06–T08、T10、T20。P:compare，V:compare。

- [x] T23.01 V 选择两个不同模型未确认费用提示 → `expect(submissions).toBe(0)`。
- [x] T23.02 P 选择两个相同别名或图片输出 → `assert status==422 and calls==0`。
- [x] T23.03 P 两个模型收到同一问题 → `assert input_hash_a==input_hash_b and checkpoint_a!=checkpoint_b`。
- [x] T23.04 P A 先失败、B 后成功 → `assert statuses==['failed','completed'] and terminal_count==1`，组结果为成功。
- [x] T23.05 V 仅 B 成功时 → `expect(canContinueBeforeChoice).toBe(false)`，仍展示 B 的用量和正文。
- [x] T23.06 P 采用 B 后追问 → `assert next_messages==selected_b_path`，不夹带 A 或其他版本。
- [x] T23.07 P 两侧都要求执行写操作 → `assert image_calls==memory_writes==0`，只读检索仍可执行。
- [x] T23.08 P 取消组 → `assert running_candidates==0 and group_terminal_count==1`。
- [x] T23.09 P 两侧均失败 → `assert group_status=='failed' and adoptable==[]`，不自动重试。

### T24 · 个性化和 PC 窗口

前置：T04、T07、T21–T23。P:preferences，V:preferences。

- [x] T24.01 P 同账号另一台电脑恢复设置 → `assert other_pc==saved and other_user!=saved`。
- [x] T24.02 V 浅色、深色、跟随系统分别触发系统变化 → `expect(actualTheme).toBe(expectedTheme)`，只在跟随时改变。
- [x] T24.03 V 逐项修改主题色、字号、内容宽度、气泡/文档布局与代码主题 → 各参数例 `expect(applied).toEqual(saved)`，刷新仍一致。
- [x] T24.04 V 选择 Enter 或 Ctrl+Enter 发送 → `expect(submissions).toBe(1)`，不匹配组合只换行。
- [x] T24.05 V 中文输入法正在选词时按 Enter → `expect(submissions).toBe(0)`。
- [x] T24.06 V 手动上滚后继续接收消息 → `expect(scrollTop).toBe(before)`，返回底部后按偏好跟随。
- [x] T24.07 V 已有会话指定模型与思考档位 → `expect(actual).toEqual(chatOverride)`，新会话继承全局默认。
- [x] T24.08 V 保存面板展开偏好后重开工作区 → `expect(traceOpen).toBe(savedPreference)`。
- [x] T24.09 L 阶段演示：在 1024×768、1440×900 两种 PC 窗口检查长代码、双栏回答和侧栏 → 输入框可用，整页不横向溢出；另一个浏览器登录后恢复设置。

**2026-12-21 阶段 08 本机验收：34/34。** 后端 253/253、前端 88/88，类型检查、生产构建、`0011_preferences` 隔离库重复升级和差异检查通过。Chrome 在 1440×900、1024×768 验证富文本、代码、两栏采用、刷新与追问；本机中文语音启动和停止事件通过，另一独立浏览器上下文恢复同账号偏好。双模型为离线替身，未实测付费模型。详见[第八课](../../learning/08.md)。

## 09 · 主管和六个专项智能体

### T25 · 先分别验证每个角色

前置：T08、T09、T17、T18、T20、T23。P:roles，V:mode。任务路由使用固定主管输出，不以随机自然语言作为断言。

- [x] T25.01 V 新会话默认单图，创建多图会话后 → `expect(canSwitchInPlace).toBe(false)`，可通过新会话或分支切换。
- [x] T25.02 P 简单问候由主管直答 → `assert delegations==0`，没有额外子图调用。
- [x] T25.03 P Chat 接受写作任务 → `assert role=='chat' and write_tool_calls==0`。
- [x] T25.04 P Search 接受公开资料问题 → `assert role=='search' and sources==verified_web_sources`。
- [x] T25.05 P RAG 接受讲义检索 → `assert retrieved_libraries==[selected_kb_id]`。
- [x] T25.06 P Image 接受未确认的绘图任务 → `assert confirmation_needed and image_calls==0`。
- [x] T25.07 P Code 接受代码排错任务 → `assert analyzed and execution_count==0`，不授予绘图工具。
- [x] T25.08 P Document 接受多文件对比 → `assert read_ids==authorized_ids`，不读取未选文件。
- [x] T25.09 P 主管指定不存在的角色 → `assert task_rejected and unknown_role_calls==0`。
- [x] T25.10 P 同一输入以单图运行 → `assert supervisor_calls==0`，原单图仍可独立使用。

### T26 · 编排与失败恢复

前置：T25。P:schedule，V:subgraphs。并发断言使用屏障或事件，不以固定休眠时长推断。

- [x] T26.01 P 传入重复任务 ID、环或未知依赖 → 每例 `assert rejected and started==[]`。
- [x] T26.02 P 三个独立只读任务就绪 → `assert peak_readers==2`，第三个等空位。
- [x] T26.03 P 有副作用的任务同时就绪 → `assert write_overlap==0`。
- [x] T26.04 P 汇总依赖文档与搜索 → `assert summary_start>=max(doc_end,search_end)`。
- [x] T26.05 P 两个子图反序结束 → `assert results_by_id==expected_by_id`，引用不串任务。
- [x] T26.06 P 搜索失败、文档成功 → `assert document_kept and dependent_skipped and error_explained`。
- [x] T26.07 P 多子图共同申请预算 → `assert tools<=6 and generations<=12`，不是每个子图各有一份。
- [x] T26.08 P 父运行被取消 → `assert remaining_children==0 and unscheduled_starts==0`。
- [x] T26.09 V 折叠一个子图 → `expect(visibleSiblings).toEqual(expectedSiblings)`，其他任务耗时和来源仍归属正确。
- [x] T26.10 L 阶段演示：固定相同讲义、问题和模型，分别运行单图和多图 → 记录调用顺序、引用、耗时、用量与失败差异；不可仅以调用次数评价好坏。

**2026-12-21 阶段 09 本机验收：20/20。** 后端 286/286、前端 91/91，类型检查、构建和 `0011_preferences` 隔离库结构检查通过。Chrome 以同一讲义、问题和离线模型验证单图/多图、搜索超时、刷新与分支。主管和子图按候选共享 6 次工具与 12 次生成上限，失效资料及记忆按依赖复核。未调用真实付费模型或搜索服务。详见[第九课](../../learning/09.md)。

## 10 · 可选基础设施与完整本地部署

### T27 · 缓存和对象存储逐项替换

前置：T03、T06、T11、T14；P 用故障替身，L 另需获准启动的隔离服务。P:infra。

- [x] T27.01 P Redis 正常时撤销会话 → `assert old_jwt_status==401`，撤销标识不早于 JWT 过期。
- [x] T27.02 P Redis 离线 → `assert fallback_revoked_status==401`，MySQL 也不可用时拒绝授权。
- [x] T27.03 P 两个进程共享同一限流窗口 → `assert third_request_status==429`（测试阈值 2）。
- [x] T27.04 P 旧记忆仍在缓存 → `assert old_version not in model_input`，以最新有效记录为准。
- [x] T27.05 P 一个进程发取消、另一个执行 → `assert remaining_calls==0`，缓存不可用时仍复核运行状态。
- [x] T27.06 P 切换新写入到 MinIO 后读取历史本地文件 → `assert old_bytes==original and new_backend=='minio'`。
- [x] T27.07 P 乙尝试读取甲的对象 → `assert status==404 and object_reads==0`。
- [x] T27.08 L `docker compose -f deploy/compose.infra.yaml config -q` → 退出码 0，不打印凭据。
- [x] T27.09 L 用隔离卷启动获准的基础服务，前后端仍在本地 → 新对象可下载，重启缓存后已注销的令牌仍不可用。

### T28 · 完整部署与恢复

前置：T27。P:migrate_storage。L 仅操作本次建立的隔离环境；先备份、验证恢复，不删除原库或原卷。

- [x] T28.01 P 目标对象校验值不同 → `assert switched==False and active_backend=='local'`。
- [x] T28.02 P 相同清单重复复制 → `assert duplicate_copies==0 and source_hash==target_hash`。
- [x] T28.03 L 在隔离库恢复备份 → 逐表行数和抽样原件 SHA-256 一致，再重建索引验证样例引用。
- [x] T28.04 L `docker compose -f deploy/compose.yaml config -q` → 退出码 0，服务地址仅开放本机，数据库健康后才启动应用。
- [x] T28.05 L 按总计划 T28 在专用测试环境构建并启动，访问 `/api/health` → HTTP 200；无真实凭据也能检查健康。
- [x] T28.06 L 开启隔离测试流，`node deploy/smoke.mjs` → 首段先于终态到达；非测试配置没有测试端点。
- [x] T28.07 L 仅重启本次部署的测试栈 → 普通历史及文件仍可读，临时会话不恢复。
- [x] T28.08 L 在演练环境切回旧指针 → 原数据库和文件仍可访问，变更可回滚，不覆盖原件。
- [x] T28.09 L 阶段演示：依次验证纯本地、本地应用加容器服务、完整 Compose 三种启动路径 → 各自通过健康检查与普通会话读取；不部署公网。

**阶段 10 本机验收（2026-12-21）：** T27.01–09、T28.01–09 已通过。使用独立容器库和合成账号，Chrome 覆盖三种运行方式。备份恢复逐表核对 19 张表及原件，重建后发起新查询验证引用；重复迁移不重写，回滚后两套原件仍可读。详见[第十课](../../learning/10.md)。仅本机演练，不代表真实模型或公网环境已验收。

## 评审与交接

模块内可以随时停在已验证的小步骤；下一次从首个未通过的编号继续。完成一个模块后检查总计划对应接口及回归，不再把整个模块当作一次大改动。每阶段汇报「已通过编号、未通过或受阻编号及原因、真实服务验证状态、复现方法、下一步」。以上均为计划，不代表实现、测试或授权已发生。
