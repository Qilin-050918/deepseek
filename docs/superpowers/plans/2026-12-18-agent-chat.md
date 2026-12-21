# Agent 聊天助手教学项目 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 Windows 上从零构建仅面向 PC 的中文聊天助手，能用同一案例验证单智能体与多智能体在工具调用、记忆、质量和成本上的差别。

**Architecture:** 前端只访问同源 `/api`；FastAPI 控制身份、资源、运行和事件，LangGraph 只负责决策与编排，LangChain 连接模型与工具。MySQL 是业务事实来源，ChromaDB 是可重建索引；先本地运行，再接 Redis、对象存储与容器。十个阶段共用接口和测试夹具，每阶段交付可单独演示的增量，不并行开发尚未稳定的接口。

**Tech Stack:** Vue 3、TypeScript、Vite、Vue Router、Element Plus、SCSS、Pinia、Axios、Fetch/SSE、pnpm；Python 3.12、uv、FastAPI、SQLAlchemy 2.0、asyncmy、Alembic、MySQL 8、LangChain、LangGraph、硅基流动、Tavily、ChromaDB；后期 Redis、MinIO、Docker Compose。

**Spec:** [已批准的设计](../specs/2026-12-18-agent-chat-design.md)。执行前同时阅读设计与本计划。当前是计划评审，不是执行授权。

## Global Constraints

- 教学方式 B：每阶段先讲原理与用途，再列中文文件、依赖、操作和验收方案，等确认后由助手完整实现、测试、演示并复盘。不留核心功能给学生补写。涉及 3 个及以上文件改动时必须先获方案确认。遇到报错先用中文解释再修复。
- 不把确认设计或评审计划当作安装软件、发起付费调用、删除数据、迁移现有库或上线的授权。禁止使用聊天里出现过的密钥；只在后端读取用户重新配置的密钥。不得修改 `settings.json`。当前不是 Git 仓库，不初始化、不提交；将来仅在用户明确要求后按每任务检查点分批提交。
- 仅 PC，不做手机或平板适配。单智能体默认；新会话或分支选图，既有会话内固定。联网完全由 Agent 决定，不提供手动搜索模式。模型标识与价格先验证；真实调用未测必须标注，不能以模拟通过替代接通。
- 每候选最多 6 次工具调用、12 次生成模型调用，主管和子图共享。输入不能指定所有者。所有资源查所有者及父级，跨用户返回 404。执行面板不返回内部思维链、系统提示词、原始日志或敏感参数。
- 原件每批最多 10 个、100 MB；图片 10 MB、文档 50 MB、代码 5 MB、ZIP 50 MB、音频 50 MB、视频 100 MB，音视频单文件最长 15 分钟；ZIP 解压最多 100 项、200 MB；个人库原件配额每用户 1 GB。按十进制字节计算，可配置。
- 未绑定上传 24 小时清理，回收站 30 天。临时对话不入历史，关闭、退出即清理，异常遗留建议空闲 30 分钟过期。知识库初始分块 800 字符、重叠 100，取最相关 5 段。不得执行上传内容。
- 本地服务只绑定回环地址。自动测试使用独立的 `agent_chat_test`、临时目录、模拟时钟及模型，无真实外发。测试库身份不符立即停止。单独取得许可后才使用真实账号、合成样例、明确费用上限做联调。

## Review Focus

1. 中文字符和事件分隔符恰好跨多个网络分片：不乱码、不丢最后一段、不同候选不串行（T07）。
2. 双击发送、断线重试与停止恰逢完成：不重复调用，只有一个组终态，刷新不会重发（T06）。
3. 从旧消息分支后清空原会话：副本仍能访问有权使用的附件，旧摘要和删除的后继消息不泄漏（T10、T15）。
4. 删除记忆或文档后索引服务暂时离线：旧向量不能再次送入模型，即使另一个账号使用同名资料（T12、T17）。
5. 双模型对比一侧失败、另一侧晚到：不丢可用回答、不自动采纳、不重复绘图或写记忆（T23）。

---

## 从一个可以单独验证的行为开始

**执行入口：[逐步测试清单](2026-12-18-agent-chat-steps.md)。** 原 T01–T28 是功能模块，不再是一次性开发的单位。每次只选一条 `Txx.yy`，从本页同号模块查实现文件、接口与依赖，从清单查输入、测试和通过条件。先看见该行为的测试失败，再写实现；当前编号与同模块回归都通过后才勾选。无需等整页、整套接口或整个阶段完成再测试。

| 阶段 | 模块与每模块步数 | 合计 | 阶段演示或可见结果 |
| --- | --- | ---: | --- |
| 01 本地启动 | T01 后端 5、T02 前端 8 | 13 | 直连与代理同样返回健康状态，掉线可恢复 |
| 02 登录隔离 | T03 认证 11、T04 私有会话 7 | 18 | 乙不能读取甲的会话，注销后旧令牌失效 |
| 03 模型与流 | T05 能力 9、T06 运行 11、T07 流接收 10 | 30 | 中文不乱码，中断和刷新不重复发起生成 |
| 04 单智能体 | T08 工具循环 7、T09 搜索 11 | 18 | 直答和检索两条路径可追溯 |
| 05 会话记忆 | T10 分支 8、T11 短期 9、T12 长期 8、T13 侧栏 10 | 35 | 三种记忆边界可复现，分支与导出不串内容 |
| 06 文件与知识库 | T14 上传 13、T15 解析 11、T16 索引 8、T17 检索 8 | 40 | 从选中资料定位原文，删除即失效 |
| 07 多模态 | T18 图片 7、T19 音视频 8、T20 绘图 9 | 24 | 扫描页、时间戳和生图授权分别验证 |
| 08 PC 交互 | T21 渲染 7、T22 操作 9、T23 对比 9、T24 偏好 9 | 34 | 两路回答不混淆，设置跨电脑恢复 |
| 09 协作 | T25 角色 10、T26 编排 10 | 20 | 子任务有依赖、预算、权限和取消边界 |
| 10 部署 | T27 基础设施 9、T28 全栈与恢复 9 | 18 | 验证三种运行方式和可回退迁移 |
| **合计** | **28 个模块** | **250** | **163 项后端、58 项前端、24 项本地检查与联调、5 项需授权的外部实测** |

清单是唯一的单步进度记录。下方每个模块的复选框作为汇总验收项，不能用勾选汇总项替代单步结果。P/V 的单步编号替代原示例测试函数名；全文件命令仍用于回归。每阶段只为当前实际要改的内容申请确认，不会要求用户在每条测试后重复批准。

## 执行约定与文件地图

**起点：** 只有设计与计划文档。此前终端识别到 Node 24.18.0、uv 0.12.3，未找到 pnpm、mysql、docker 命令；这不能证明机器没有安装相应服务。阶段 1 不依赖数据库、模型或 Docker。先确认当前路径和版本，发现文件已存在时检查并保留用户修改。

**路径简写：** `B/` = `backend/app/`，`F/` = `frontend/src/`，`M/` = `backend/alembic/versions/`，花括号逐一展开。任务中 `+` 新建、`~` 修改；新增后端路由在 `B/main.py:create_app` 注册，前端页面在 `F/router.ts` 注册；新增依赖同步修改对应的清单与锁文件。各任务测试名和下列规则一起确定准确路径。

| 责任 | 目录或入口 | 约束 |
| --- | --- | --- |
| 启动 | `B/main.py`、`B/config.py`、`F/main.ts`、`F/App.vue` | 注入配置与服务；视图不直接访问供应商 |
| 身份、会话 | `B/auth/`、`B/chat/`、`F/auth/`、`F/chat/` | 以消息父链和选中版本为准，不拼接所有历史 |
| 运行、模型与图 | `B/runs/`、`B/providers/`、`B/agents/`、`F/runs/` | 一个运行组发一条流，图只产出内部事件 |
| 记忆与资料 | `B/memory/`、`B/files/`、`B/kb/`、`B/media/`、`F/library/` | 权限先于检索，原件、索引、摘要生命周期分开 |
| 基础设施 | `B/db.py`、`B/infra/`、`backend/alembic/`、`deploy/` | 业务依赖协议，不依赖本地目录或 Redis 可用性 |
| 教材 | `docs/learning/01.md` 至 `docs/learning/10.md` | 每阶段最后一项新建对应编号文件，含原理、关键调用路径、复现命令、实测结果、常见错误和小结 |

**测试与检查点。** 所有命令从项目根目录的 Git Bash 执行。下面 `P(name)`、`V(name)` 是命令简写，不是要安装的工具。每个任务标明的新测试文件由下表确定；断言中的变量是该测试用给定场景准备的数据，按 pytest / Vitest 的断言书写。先写断言并确认预期失败，再实现。一个任务有多项断言时逐条重复这个循环。失败若源于依赖、网络或数据库未启动，先排除环境问题，不能算预期失败。

| 简写 | 文件与执行命令 |
| --- | --- |
| `P(name)` | 新建 `backend/tests/test_name.py`，运行 `uv run --directory backend pytest -q tests/test_name.py`，将 `name` 替换为任务给出的名称 |
| `V(name)` | 新建 `frontend/tests/name.spec.ts`，运行 `pnpm --dir frontend exec vitest run tests/name.spec.ts`，替换 `name` |
| 绿灯 | 重跑本项列出的全部命令，退出码 0、目标断言全通过、无意外跳过。留存本项文件清单和结果作为独立提交边界。未授权时不执行 Git 操作。 |
| 阶段门 | 执行 `uv run --directory backend pytest -q`、`pnpm --dir frontend exec vitest run`、`pnpm --dir frontend run build`，预期测试全绿、类型检查和构建退出 0；完成本阶段末列出的手工演示、教材和讲解，记录阻塞项，等下一阶段确认。 |

**共享类型。** Python 异步签名写返回的业务值而非协程外壳。ID 为 UUID 字符串，时间为 UTC。`Scope(user_id,session_id)` 仅由认证层构建；`Chat(id,owner_id,mode,temporary,head_id,model,kb_id)`；`Message(id,parent_id,role,text,status,attachment_ids)`；`RunInput(request_id,parent_id,text,attachment_ids,kb_id,models,effort,output)`，`models` 为一到两个别名，`output` 为 `text|image`；`Run(id,chat_id,status)`；`Event(run_id,seq,candidate_id?,type,data)`；`Source(id,title,locator,url?)`。Python 结构按任务落在对应领域的 `types.py`，前端同名字段保持 snake_case，空引用为 null。HTTP 错误统一 `{code,message}`，缺身份 401、缺权限的资源 404、状态冲突 409、类型/参数错误 422、超限 413、限流 429。

**跨阶段接口核对。** `B/auth/types.py` 定义 Scope；`B/chat/types.py` 定义 Chat、Message，T13 加 `ChatPage(items: list[Chat], next_cursor: str | None)`；`B/runs/types.py` 定义 RunInput、Run、Event、Source，`F/runs/types.ts` 对应的事件名为 RunEvent。`B/providers/types.py` 定义 `ModelRoute(router,answer,params)` 和 `ModelChunk(text,tool_calls,usage)`；T08 增加 `siliconflow.py:decide(route: ModelRoute, messages: list[Message], tools: list[BaseTool]) -> ModelChunk`，只供图内部路由。`B/agents/state.py` 持有单个候选的 `TaskContext`，T25 将 Task、TaskResult 定义在 `B/agents/roles.py`。工具通过上下文获取身份和取消信号，不从模型参数获取。内部事件入队时不决定顺序，对外仅 `B/runs/stream.py` 分配递增序号及唯一组终态，T23 的比较器不另发组终态。

**迁移规则。** 每次新增 `M/` 文件都要关联上一版本并导入对应映射元数据，在隔离库执行 T03 的升级与检查命令，预期唯一头等于本任务新增文件的修订号；同时从上一版本验证升级能保留已有记录。普通会话和临时会话用不同存储，T11 之后的所有持久写入入口必须先分流，不能在写入后再靠删除模拟临时模式。

## 阶段 01 · 两个进程跑通一个请求

本课解释浏览器、Vite 代理、FastAPI 三者的边界。先运行 `node -v`、`uv --version`、`uv python list --only-installed`、`command -v pnpm`。缺失项列出安装方法与影响，确认后再安装；不重复安装 Node 等已有工具。

### T01 · 无数据库也能启动的健康端点

**文件：** + `.gitignore`、`README.md`、`backend/{pyproject.toml,uv.lock,.python-version,.env.example}`、`B/{__init__.py,config.py,main.py}`；测试 `P(health)`。

**接口：** 环境 → `config.py:load_settings() -> Settings` → `main.py:create_app() -> FastAPI`，模块导出 `app`；`GET /api/health` 不连接数据库或供应商。

- [ ] 获安装许可后建立 Python 3.12 的 uv 应用，加入 FastAPI、uvicorn、pydantic-settings；开发组 pytest、pytest-asyncio、httpx。配置 pytest 从 `backend/` 导入 `app`。忽略 `.env`、`.venv`、`node_modules`、构建目录、私有数据、向量、缓存、日志和 `.superpowers/`，示例只留空值。
- [ ] 写 `test_health_without_secrets`：清空外部配置，用 TestClient 请求，`assert r.status_code == 200 and r.json() == {"status":"ok"}`；`assert 'key' not in r.text.lower()`。
- [ ] 运行 `P(health)`，预期未定义 `create_app` 或路由 404。
- [ ] 实现上述入口与配置，缺少可选服务不影响健康检查；README 记录版本、初始化和本地命令。
- [ ] 绿灯 `P(health)`。启动 `uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload`，运行 `curl -fsS http://127.0.0.1:8000/api/health`，预期只有 `{"status":"ok"}`。

### T02 · PC 聊天外壳与真实代理

**文件：** + `frontend/{package.json,pnpm-lock.yaml,index.html,tsconfig.json,vite.config.ts}`、`F/{main.ts,App.vue,router.ts,api.ts,theme.scss,chat/Workspace.vue}`；~ `README.md`；测试 `V(shell)`。

**接口：** T01 健康接口 → `api.ts:getHealth(): Promise<{status:'ok'}>`；`Workspace.vue` 展示连接状态、历史栏、欢迎区和执行抽屉入口。

- [ ] 经许可在 `frontend/` 建立 Vue 3 TS 清单，加入 Vue Router、Pinia、Element Plus、Axios，开发依赖 Vite、Vue 插件、TypeScript、vue-tsc、sass、Vitest、jsdom、Vue Test Utils。固定 pnpm 版本与锁文件；`build` 先 `vue-tsc --noEmit` 再 `vite build`。
- [ ] 写 `shell_connects`：模拟成功和网络失败分别 `expect(wrapper.text()).toContain('服务已连接')` 和 `expect(wrapper.text()).toContain('无法连接后端')`；`expect(wrapper.find('[data-test="search-mode"]').exists()).toBe(false)`。
- [ ] 运行 `V(shell)`，预期缺视图或连接状态。
- [ ] 创建入口、路由 `/`、SCSS 变量和 Axios 同源实例；Vite 仅监听 `127.0.0.1:5173`，代理 `/api` 到 `127.0.0.1:8000` 并保留路径。先不提供假聊天回复。补 README 的双终端命令。
- [ ] 绿灯 `V(shell)`；运行 `pnpm --dir frontend dev`，浏览器打开 `http://127.0.0.1:5173`，确认真实健康请求为 200，断开本次启动的后端时可重试。阶段门 01：能解释从组件到健康接口的完整路径。

## 阶段 02 · 用户身份与资源归属

### T03 · 测试库、迁移和登录撤销

**文件：** + `backend/alembic.ini`、`backend/alembic/{env.py,script.py.mako}`、`M/0001_auth.py`、`B/db.py`、`B/auth/{types,models,service,routes}.py`、`backend/tests/conftest.py`；~ `B/config.py`、`backend/.env.example`；测试 `P(auth)`。

**接口：** T01 Settings → `db.py:session() -> AsyncIterator[AsyncSession]`、`auth/service.py:require_scope(request: Request) -> Scope`；`/api/auth/{register,login,logout}` POST、`/api/auth/me` GET。

- [ ] 确认本地 MySQL 8 服务、独立库及最小权限账号后再加 SQLAlchemy 2.0、asyncmy、Alembic、PyJWT、argon2-cffi。测试配置只接收独立 `TEST_DATABASE_URL`，核验实际库名再迁移；夹具为每个测试建隔离账号，不清理业务库。
- [ ] 写 `test_auth_cycle`：`assert (registered,duplicate,bad_login,me,after_logout)==(201,409,401,200,401)`；`assert stored.startswith('$argon2id$') and 'HttpOnly' in cookie`；`test_wrong_test_db` 断言非测试库抛 `ValueError`。
- [ ] 运行 `P(auth)`，预期认证入口不存在。
- [ ] 迁移用户唯一名和登录会话表。密码 Argon2id；JWT 含用户、会话、过期时间，校验固定算法及会话撤销状态。Cookie HttpOnly、SameSite=Lax，生产 Secure；开发期建议 30 分钟过期。写操作校验同源和 CSRF，登录前用 `GET /api/auth/csrf` 获取令牌，登录后轮换；进程内限制登录频率。
- [ ] 配置仅指向测试库的迁移环境，运行 `uv run --directory backend alembic upgrade head` 两次和 `uv run --directory backend alembic current`，预期当前唯一头 `0001_auth`，第二次无额外变更。绿灯 `P(auth)`。

### T04 · 认证页面与首个私有会话

**文件：** + `M/0002_chats.py`、`B/chat/{models,types,service,routes}.py`、`F/auth/{Login.vue,session.ts}`；~ `F/{api.ts,router.ts,chat/Workspace.vue}`；测试 `P(ownership)`、`V(login)`。

**接口：** T03 Scope → `chat/service.py:owned_chat(scope: Scope, chat_id: str) -> Chat`；`POST /api/conversations`、`GET /api/conversations/{id}`；`session.ts:restore(): Promise<boolean>`。

- [ ] 写 `test_private_chat`：`assert (owner_read,other_read,no_cookie,cross_origin,missing_csrf)==(200,404,401,403,403)`；`logout_clears_state`：`expect(store.user).toBeNull()`、`expect(router.currentRoute.value.path).toBe('/login')`。
- [ ] 运行 `P(ownership)`、`V(login)`，预期私有会话或路由守卫缺失。
- [ ] 迁移会话表，查询同时限定所有者；账号注册确认密码、登录、刷新恢复、退出清 Pinia。Axios 和后续 Fetch 共用 `api.ts:requestHeaders(): Promise<Record<string,string>>`，401 返回登录，禁止把 JWT 存入 localStorage。
- [ ] 绿灯 `P(ownership)`、`V(login)`。阶段门 02：两个独立浏览器登录，乙拿到甲的会话 ID 仍返回 404；后续下载、取消和检索在各自任务延续该用例。

## 阶段 03 · 模型、消息和 SSE

### T05 · 能力清单与思考控制

**文件：** + `B/providers/{types,catalog,siliconflow,routes}.py`、`backend/models.example.toml`、`F/chat/ModelPicker.vue`；~ `B/config.py`、`F/chat/Workspace.vue`；测试 `P(models)`、`V(models)`。

**接口：** `catalog.py:resolve(alias: str, effort: str, needs_tools: bool) -> ModelRoute` 返回路由模型、回答模型、实际参数；`siliconflow.py:generate(route: ModelRoute, messages: list[Message]) -> AsyncIterator[ModelChunk]`。`GET /api/models` 只给公开别名、能力和可用状态。

- [ ] 写 `test_capabilities`：`assert set(binary.efforts)=={'auto','off','on'}`、`assert split.router != split.answer`、`assert fake.calls == 0`（未授权外发）；`hides_unsupported`：`expect(options).not.toContain('高')`。
- [ ] 运行 `P(models)`、`V(models)`，预期缺能力解析。
- [ ] 引入 LangChain 与硅基流动兼容适配器。按设计第 6 节候选核验实际模型 ID、费用、流式、工具、窗口和推理兼容性，记录来源、日期和已验证能力；缺凭据禁用真实调用，测试替身仅在测试注入。自动强度按任务复杂度在已验证选项内选，原生预算支持时映射关闭/低/中/高，不支持的手动值返回 422。首次使用说明数据去向，显示真实路由分工，不展示私有推理内容。
- [ ] 绿灯 `P(models)`、`V(models)`；另获授权时用无个人数据的一轮短答验证真实流和可用推理参数，记录账单口径；未授权标记未验证。

### T06 · 运行组、幂等和取消

**文件：** + `M/0003_runs.py`、`B/runs/{types,models,service,stream,routes}.py`、`B/chat/history.py`；~ `B/chat/models.py`；测试 `P(runs)`。

**接口：** T04 `owned_chat` + T05 `generate` → `service.py:begin(scope: Scope, chat_id: str, body: RunInput) -> tuple[Run,bool]`（是否新建）、`stream.py:events(run: Run) -> AsyncIterator[Event]`、`service.py:cancel(scope: Scope, run_id: str) -> Run`。`history.py:path(scope: Scope, chat_id: str, head_id: str | None) -> list[Message]`。

- [ ] 写 `test_duplicate_and_cancel_race`：`assert a.id == b.id and provider.calls == 1`、`assert len(terminals)==1 and seqs==list(range(1,len(seqs)+1))`；`test_private_run`：`assert (other_get,other_cancel,parallel_send)==(404,404,409)`；`assert partial not in next_path`。
- [ ] 运行 `P(runs)`，预期重复请求产生两次调用或缺端点。
- [ ] 迁移消息、版本、运行组、候选、可见事件及引用表。短事务锁会话，先查 `(user_id,chat_id,request_id)` 唯一键，再检查活跃组；同键不同正文拒绝。`POST /api/conversations/{id}/runs` 新建返回 SSE，重复返回 200 JSON 既有状态。数据库条件更新决定唯一终态；流期间不持有长事务。
- [ ] 生成 `run.started`、`answer.delta`、`usage` 与组终态；`GET /api/runs/{id}` 返回已保存快照，`POST /api/runs/{id}/cancel` 幂等。断开清理任务、保存中断部分；启动时中断遗留运行，禁止自动重发。
- [ ] 绿灯 `P(runs)`；验证无 `candidate_id` 的组级终态只能出现一次。

### T07 · 浏览器分片解析、停止与恢复

**文件：** + `F/runs/{types,stream,store}.ts`、`F/chat/{Composer,Transcript}.vue`；~ `F/chat/Workspace.vue`；测试 `V(stream)`。

**接口：** T04 `requestHeaders()` + T06 流 → `stream.ts:readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<RunEvent>`、`store.ts:send(chatId: string, input: RunInput): Promise<void>`、`stop(): Promise<void>`。

- [ ] 写 `split_utf8_and_crlf`：把两个候选的中文事件按单字节切开并重复一帧，`expect(textByCandidate).toEqual({a:'你好',b:'再见'})`；`stop_then_reload`：`expect(cancelCalls).toBe(1)`、`expect(sendCalls).toBe(1)`。
- [ ] 运行 `V(stream)`，预期解析器缺失或中文乱码。
- [ ] 使用流式 TextDecoder，跨块保留未完整帧，兼容 LF/CRLF、多行 data、结束刷新；按组序号去重、按候选分流，重复请求的 JSON 直接恢复。停止使用独立请求和 AbortController，刷新只 GET。欢迎区首次发送后移到底部，支持重试但使用新请求 ID。
- [ ] 绿灯 `V(stream)`。阶段门 03：演示输入、分片、停止、刷新、重试和模型切换，标明真实或模拟来源。

## 阶段 04 · 单图与自主联网

### T08 · 有预算的工具循环

**文件：** + `B/agents/{state,budget,single,tools}.py`；~ `B/{runs/stream,providers/siliconflow}.py`；测试 `P(single)`。

**接口：** T05、T06 → `state.py:TaskContext(scope,chat,run,candidate_id,budget,cancelled)`；`single.py:run_single(ctx: TaskContext, body: RunInput) -> AsyncIterator[Event]`；`tools.py:allowed(ctx: TaskContext) -> list[BaseTool]`；`budget.py:Budget.reserve(self, kind: Literal['tool','generation']) -> bool`，所有子图使用 `ctx.budget` 的同一实例。

- [ ] 写 `test_direct_and_loop`：`assert direct.tools==0`、`assert looping.tools==6 and looping.generations<=12`、`assert endless.generations==12`；`assert 'system_prompt' not in public_data`。
- [ ] 运行 `P(single)`，预期未加载 LangGraph 图。
- [ ] 加 LangGraph；StateGraph 串联上下文、路由、条件边、ToolNode、回到决策及最终回答。每次调用前原子扣减候选预算，在每个节点与分片检查取消；拒绝未授权工具。只转发最终节点可见文本，超限给出已完成和缺失部分。
- [ ] 绿灯 `P(single)`，确认拒绝第 7 次工具、第 13 次生成调用且有终态。

### T09 · 搜索、出处和执行面板

**文件：** + `B/agents/search.py`、`F/runs/{TracePanel,Citations}.vue`；~ `B/agents/tools.py`、`F/{runs/store.ts,chat/Workspace.vue}`；测试 `P(search)`、`V(trace)`。

**接口：** T08 工具注册 → `search.py:search_public(query: str, ctx: TaskContext) -> list[Source]`；T07 消费 `node.started/completed/failed`、`tool.started/completed/failed`、`citation`、`usage`。

- [ ] 写 `test_private_and_empty_search`：`assert greeting.calls==0 and news.calls==1`、`assert secret not in sent_query and failed.sources==[]`；`trace_is_optional`：`expect(unknownUsage).toBe('未提供')`、`expect(cancelCalls).toBe(0)`（折叠面板）。
- [ ] 运行 `P(search)`、`V(trace)`，预期工具未注册或卡片不出现。
- [ ] Tavily 只接受经校验的公开关键词，不提供原文、历史、附件或私密数据，没有安全查询词则请求补充；网页只当数据。出处由实际结果 ID 映射标题与安全 URL。超时、空结果显示未核实；面板按真实事件显示节点、摘要、命中数、错误、耗时与用量，支持重新查看。
- [ ] 绿灯 `P(search)`、`V(trace)`。阶段门 04：比较普通问候与时效问题的图路径，不添加搜索开关。

## 阶段 05 · 会话、记忆与生命周期

### T10 · 消息树、版本与回收站

**文件：** + `M/0004_history.py`、`B/chat/{branches,trash}.py`；~ `B/chat/{models,history,routes}.py`；测试 `P(branches)`。

**接口：** T06 `path` → `branches.py:fork(scope: Scope, chat_id: str, at_id: str, mode: str) -> Chat`、`select_version(scope: Scope, chat_id: str, message_id: str) -> Chat`、`trash.py:purge_due(now: datetime) -> int`。

- [ ] 写 `test_fork_purge`：`assert branch_texts==['问题','采用版本'] and '后继' not in branch_texts`、`assert old_summary not in branch_context`；`assert (day29,day30)==(0,1)`，异账号恢复 404。
- [ ] 运行 `P(branches)`，预期仅有线性历史。
- [ ] 迁移文件夹、会话标记、分支来源和删除时间。分支复制选定父链的消息快照，重建本地 ID，不复制后继路径；编辑从被编辑项的父节点开始。选版本只沿有效父链。删除消息先给影响预览，确认后只改本会话；回收站隔离、恢复及到期清理执行记录，明确长期记忆独立保留。
- [ ] 绿灯 `P(branches)`，恢复后可读，永久清理不损坏副本。

### T11 · 短期记忆、摘要和临时对话

**文件：** + `M/0005_summaries.py`、`B/memory/{context,ephemeral}.py`；~ `B/{chat/service,chat/routes,runs/service,runs/stream,agents/single,auth/routes}.py`、`F/chat/Workspace.vue`；测试 `P(context)`、`V(temporary)`。

**接口：** T08、T10 → `context.py:build_context(ctx: TaskContext, window: int, reserved: int) -> list[Message]`、`ephemeral.py:close(scope: Scope, chat_id: str) -> None`。

- [ ] 写 `test_budget_and_branch`：`assert tokens+reserved<=window and last_turn in kept`、`assert stale_summary not in kept`；`test_ephemeral_exit`：`assert persisted_rows==0 and remaining_checkpoints==0`；`temporary_refresh_warning`：`expect(canFavorite).toBe(false)`。
- [ ] 运行 `P(context)`、`V(temporary)`，预期临时运行被持久化或裁剪错误。
- [ ] 用 LangGraph 进程内 Checkpointer，键含用户、会话、路径版本与候选；MySQL 存摘要覆盖区间与版本指纹。按预算摘要早期完整轮次，失败保留有限窗口并提示，编辑后失效。临时会话使用单独的内存运行与消息仓库，禁用持久化、标题、收藏和长期记忆，保留经授权的库只读入口；提示刷新不恢复，关闭/退出清理，空闲 30 分钟兜底。
- [ ] 绿灯 `P(context)`、`V(temporary)`，重启普通聊天能重建，临时聊天不可恢复。

### T12 · 可撤销的长期记忆

**文件：** + `M/0006_memories.py`、`B/memory/{models,vectors,service,routes}.py`、`F/library/Memories.vue`；~ `B/agents/tools.py`；测试 `P(memories)`、`V(memories)`。

**接口：** T11 + `vectors.py:embed(texts: list[str]) -> list[list[float]]` → `service.py:recall(scope: Scope, query: str) -> list[str]`；`/api/memories` 提供本人列表、创建、修改和删除。

- [ ] 写 `test_revoked_vector`：模拟索引删除失败，`assert old_text not in recalled and other_user_text not in recalled`；`assert implicit_writes==0 and temporary_reads==0`；`delete_memory`：`expect(list.text()).not.toContain(oldText)`。
- [ ] 运行 `P(memories)`、`V(memories)`，预期缺记忆服务。
- [ ] 添加 ChromaDB 持久客户端和已核验嵌入适配器，记忆与资料分集合。明确保存请求才可写，拒绝自动收集敏感信息；普通会话可调用只读记忆工具。MySQL 先升级版本或失效，召回再校验所有者和当前版本，失败的索引同步任务可重试。提供查看、修改、删除页面。
- [ ] 绿灯 `P(memories)`、`V(memories)`，跨会话可见、跨用户不可见。

### T13 · 会话导航、组织与导出

**文件：** + `B/chat/{catalog,export}.py`、`F/chat/{Sidebar,Trash}.vue`；~ `B/chat/routes.py`、`F/chat/Workspace.vue`；测试 `P(catalog)`、`V(sidebar)`。

**接口：** T10 `path` → `catalog.py:list_chats(scope: Scope, query: str, cursor: str | None) -> ChatPage`（items、next_cursor）、`export.py:export_path(scope: Scope, chat_id: str, kind: str) -> bytes`。

- [ ] 写 `test_export_selected`：设两个版本和隐藏载荷，`assert selected in decoded and alternate not in decoded and token not in decoded`（md、json、pdf 参数化）；`restore_sidebar`：`expect(visibleIds).not.toContain(trashedId)`、`expect(activeId).toBe(lastAccessibleId)`。
- [ ] 运行 `P(catalog)`、`V(sidebar)`，预期列表未过滤或缺导出。
- [ ] 实现日期分组、游标分页、标题与消息搜索、首次普通回复后自动标题及首条摘要回退；支持改名、文件夹、置顶、归档、收藏、批量移入回收站、恢复、确认清空、记住上次会话、绑定模型。按选定路径构造白名单导出，PDF 使用可嵌入的中文字体，测试抽取中文文本。
- [ ] 绿灯 `P(catalog)`、`V(sidebar)`。阶段门 05：演示分支、临时会话和主动保存偏好的差异，清理测试账号数据只使用隔离夹具。

## 阶段 06 · 私有附件和知识库

### T14 · 受控存储与上传任务

**文件：** + `M/0007_files.py`、`B/files/{models,storage,limits,jobs,routes}.py`、`F/library/Uploads.vue`；~ `B/{config,memory/ephemeral}.py`、`F/chat/Composer.vue`；测试 `P(uploads)`、`V(uploads)`。

**接口：** T04 身份 → `storage.py:Storage.put(key: str, data: AsyncIterator[bytes]) -> None`、`open(key: str) -> AsyncIterator[bytes]`、`delete(key: str) -> None`；`jobs.py:enqueue(scope: Scope, file_id: str) -> str`；`/api/files` 上传、状态、下载、取消、重试。

- [x] 写 `test_batch_limits`：`assert limits_mb=={'image':10,'document':50,'code':5,'zip':50,'audio':50,'video':100}`，逐类验证边界字节允许、加一拒绝；`assert (eleven_items,over_100mb,foreign_download)==(413,413,404)`；`failed_upload`：`expect(retryFileId).toBe(failedFileId)`。
- [x] 运行 `P(uploads)`、`V(uploads)`，预期无上传路由。
- [x] 加 python-multipart，按实际读取字节、类型、像素和批次限制，随机私有键记录后端类型。受限工作池管理 queued/running/ready/failed/cancelled，注明文件和原因，重启中断可重试。普通未绑定文件 24 小时收回；临时对话独立区跟随 T11 清理。支持多选、粘贴、移除、预览和鉴权下载。
- [x] 绿灯 `P(uploads)`、`V(uploads)`，中断上传无可访问残件。

### T15 · 文档、代码、压缩包与会话附件

**文件：** + `B/files/{extract,archive,attachments}.py`；~ `B/{files/jobs,chat/branches,chat/trash,memory/context}.py`；测试 `P(extract)`。

**接口：** T14 → `extract.py:extract(data: bytes, name: str) -> list[Segment]`，`Segment(text,locator)`；`attachments.py:for_chat(ctx: TaskContext, query: str) -> list[Segment]`。

- [x] 写 `test_document_matrix`：`assert all(s.text and s.locator for s in segments)`，逐类验证页、行、段、表或幻灯片；`test_archive_policy`：`assert accepted(100,200_000_000) and not accepted(101,1) and not accepted(1,200_000_001)`；`test_forked_attachment`：`assert reads_after_purge==[False,True]`（原会话、授权副本）。
- [x] 运行 `P(extract)`，预期无解析器或缺定位信息。
- [x] 分派 pypdf、python-docx、python-pptx、openpyxl 只读缓存值、CSV、TXT/MD、JSON、禁外部实体 XML、安全 YAML、TOML、日志及常见源码。仅静态读取。ZIP 与 Office 内部压缩流限量读取，拒绝越界、绝对路径、链接、加密、嵌套包、超限，保留成员相对路径。为每类拒绝条件加 `pytest.raises(ValueError)`。
- [x] 接入 T11 上下文：短文按预算提供，长文按会话分块检索并标注节选。显式分支新增文件引用，永久删除最后引用才删原件及会话索引。附件不自动建个人库。
- [x] 绿灯 `P(extract)`；原件不可执行，普通新会话看不到旧附件。

### T16 · 个人知识库与版本化索引

**文件：** + `M/0008_kb.py`、`B/kb/{models,index,routes}.py`、`F/library/Knowledge.vue`；~ `F/chat/Composer.vue`、`B/chat/routes.py`；测试 `P(index)`、`V(knowledge)`。

**接口：** T12 `embed` + T15 `Segment` → `index.py:split(text: str) -> list[str]`、`index_document(scope: Scope, kb_id: str, file_id: str) -> int` 返回版本；`/api/knowledge-bases` 及其文档子资源。

- [x] 写 `test_chunk_and_quota`：`assert list(map(len, split('文'*1501)))==[800,800,101]`、`assert chunks[0][-100:]==chunks[1][:100]`、`assert over_1gb==413`；`knowledge_status`：`expect(selectableIds).not.toContain(failedId)`。
- [x] 运行 `P(index)`、`V(knowledge)`，预期缺索引。
- [x] 按用户事务预留原件 1 GB 配额，建立个人库新建、选择、改名、删除与文档状态、失败重试；允许绑定会话。800 字符窗口、步长 700，保持来源。ChromaDB 键含用户、库、文档、版本和嵌入模型，全部成功才激活。模型变更重建后切换，不混用维度。
- [x] 绿灯 `P(index)`、`V(knowledge)`，中断时半成品不能用于查询。

### T17 · Agentic RAG 与可信引用

**文件：** + `B/kb/retrieve.py`；~ `B/{agents/tools,kb/routes,memory/context}.py`、`F/runs/Citations.vue`；测试 `P(retrieve)`。

**接口：** T08、T16 → `retrieve.py:retrieve(ctx: TaskContext, query: str) -> list[Source]`，工具内部将链接至 `Segment` 的命中片段提供给回答节点。

- [x] 写 `test_stale_index`：`assert len(hits)<=5 and all(h.id in current for h in hits)`；模拟失效后删除索引失败，`assert recalled_deleted==[] and cross_user==[]`；`assert unbound_calls==0`。
- [x] 运行 `P(retrieve)`，预期未提供选库工具。
- [x] 仅绑定本人就绪库时开放检索；向量查询前限定用户和库，查询后复核 MySQL 版本、权限与状态，过滤后可重排取前 5。引文定位源文件和页、行或时间。无匹配明确说明；删除先禁用再清理，失败任务可重试。
- [x] 绿灯 `P(retrieve)`。阶段门 06：同一文档先临时问答，再主动建库，在另一会话检索并定位原文；删除后立即不可检索。

**阶段 06 记录：** [逐步清单](2026-12-18-agent-chat-steps.md) 的 39 项本地验收已通过，T17.08 待外部实测授权，不能用离线结果替代。操作与边界见[第六课](../../learning/06.md)。

## 阶段 07 · 图片、声音与视频

### T18 · 视觉问答与本地 OCR

**文件：** + `B/media/{vision,ocr}.py`；~ `B/{files/extract,files/jobs,agents/tools,kb/index}.py`、`F/library/Uploads.vue`；测试 `P(vision)`。

**接口：** T05、T15 → `ocr.py:ocr_pages(data: bytes) -> list[Segment]`、`vision.py:describe(ctx: TaskContext, file_id: str, question: str) -> list[Segment]`。

- [x] 写 `test_scan`：`assert pages[0].locator=='第 1 页' and '讲义' in pages[0].text`；`assert oversized_status==413 and unauthorized_vision_calls==0`；覆盖 PNG、JPEG、WebP、混合文本扫描 PDF 和空白页。
- [x] 运行 `P(vision)`，预期扫描页无文本。
- [x] 经许可安装 Pillow、PDF 渲染器和本地 OCR 适配器，先验证 Windows 模型资源；限制单图解码 2500 万像素和页处理时间，仅缺有效文字的页 OCR。视觉模型仅处理授权图片，支持对照多图和文字提问。把 OCR 或图像描述作为带定位的 T15 片段；失败不标成就绪。
- [x] 绿灯 `P(vision)`；分别报告本地 OCR、模拟视觉与真实视觉是否验证。

### T19 · 本地转写与关键帧

**文件：** + `B/media/{probe,transcribe,video}.py`；~ `B/{files/jobs,files/extract,agents/tools}.py`；测试 `P(media)`。

**接口：** T15、T18 → `probe.py:probe(path: Path) -> MediaInfo`（时长及音视频轨）、`transcribe.py:transcribe(path: Path) -> list[Segment]`、`video.py:analyse_video(ctx: TaskContext, file_id: str) -> list[Segment]`。

- [x] 写 `test_duration_and_silent_video`：`assert valid(900) and not valid(901)`、`assert silent.asr_calls==0 and silent.frames>0`、`assert all(s.locator for s in timeline)`，覆盖 MP3/WAV/M4A/MP4/MOV 及取消。
- [x] 运行 `P(media)`，预期无音轨处理失败或缺服务。
- [x] 单独确认 FFmpeg/ffprobe 与本地转写模型下载。只解码私有路径，本地参数数组调用，禁止网络输入。按时长均匀抽取至多 12 帧，与时间戳转写合并；无音轨只处理画面。取消或超时终止对应子任务并清理中间文件。使用 T16 为转写和画面描述建索引。
- [x] 绿灯 `P(media)`；用短合成媒体实测时间定位，缺解码器时返回可操作的中文提示。

### T20 · 共用的生图授权与作品库

**文件：** + `M/0009_images.py`、`B/media/{images,routes}.py`、`F/library/Paint.vue`；~ `B/{agents/tools,runs/service,memory/ephemeral}.py`、`F/chat/Composer.vue`；测试 `P(images)`、`V(paint)`。

**接口：** T14 存储 + T06 事件 → `images.py:generate_image(ctx: TaskContext, prompt: str, confirmed: bool) -> str` 返回图片 ID；`GET /api/images` 和本人下载入口。

- [x] 写 `test_image_consent_and_timeout`：`assert plain.calls==0 and confirmed.calls==1 and timeout.calls==1`、`assert temporary.gallery_count==0 and other_status==404`；`paint_defaults`：`expect(outputCount).toBe(1)`。
- [x] 运行 `P(images)`、`V(paint)`，预期无授权控制。
- [x] 聊天与绘画页复用确认入口；用户显式选生图或点击确认生成一次性授权，不能由模型授予。提示词可优化，仅展示已核验尺寸等能力；用请求 ID 去重，超时不自动重试。保存经校验的图片到私有存储，发 `image` 事件，支持预览、下载及普通作品列表。
- [x] 绿灯 `P(images)`、`V(paint)`。阶段门 07：展示一次图片提问、扫描件和视频引用及生图确认；未授权真实绘图时仅演示测试结果并说明。

**第七阶段：** 本地 OCR 和语音识别已验证。视觉与绘图没有外部测试授权。第七课使用离线适配器复现完整浏览器流程，详见[第七课](../../learning/07.md)。

## 阶段 08 · PC 交互完善

### T21 · 安全富文本与代码操作

**文件：** + `F/chat/{render.ts,RichMessage.vue,CodeBlock.vue}`；~ `F/chat/Transcript.vue`；测试 `V(render)`。

**接口：** T07 可见正文 → `render.ts:renderMessage(text: string, complete: boolean): Promise<string>`，返回净化后的 HTML。

- [x] 写 `render_incomplete_and_untrusted`：`expect(partial.textContent).toContain('const')`、`expect(root.querySelector('script,iframe,[onload],[onclick]')).toBeNull()`、`expect(externalRequests).toBe(0)`；验证表格、公式、代码与流程图。
- [x] 运行 `V(render)`，预期缺组件。
- [x] 接入 markdown-it、KaTeX、Mermaid 严格模式、highlight.js、DOMPurify，禁原始 HTML 和主动外部资源；中间帧不执行未闭合块，图形生成后再次净化。提供代码复制、折叠、语言白名单扩展名下载，图片走授权预览；宽表格、代码独立横向滚动。
- [x] 绿灯 `V(render)`，完成前后切换不重复挂载图形。

### T22 · 消息指令、反馈与本地朗读

**文件：** + `M/0010_feedback.py`、`B/chat/actions.py`、`F/chat/{MessageActions.vue,speech.ts}`；~ `B/chat/routes.py`、`F/chat/Transcript.vue`；测试 `P(actions)`、`V(actions)`。

**接口：** T06、T10 → `actions.py:apply(scope: Scope, message_id: str, action: str, value: str | None) -> dict`；`speech.ts:speakLocal(text: string): boolean`、`stopSpeech(): void`。

- [x] 写 `test_version_context`：`assert later_context==selected_path and original_unchanged`；`no_local_voice`：`expect(speakLocal('你好')).toBe(false)`、`expect(remoteCalls).toBe(0)`；测试切换会话停止播放。
- [x] 运行 `P(actions)`、`V(actions)`，预期无消息操作栏。
- [x] 组织复制、失败重发、续写、重试、重答、换模型、版本切换、编辑分支、删除预览确认、附件与执行详情；点赞/点踩互斥，单条收藏按用户持久化。朗读只选择 `localService` 中文语音，无可用语音则提示并可停止。
- [x] 绿灯 `P(actions)`、`V(actions)`，编辑不覆盖原分支。

### T23 · 两个模型并排对比

**文件：** + `B/runs/compare.py`、`F/chat/Compare.vue`；~ `B/runs/{service,stream,routes}.py`、`F/{runs/store.ts,chat/Workspace.vue}`；测试 `P(compare)`、`V(compare)`。

**接口：** T06 的运行组、T08 图、T10 版本 → `compare.py:compare(ctx: TaskContext, body: RunInput) -> AsyncIterator[Event]`、`adopt(scope: Scope, run_id: str, candidate_id: str) -> Message`。

- [x] 写 `test_partial_success`：`assert statuses==['failed','completed'] and group_status=='completed'`、`assert memory_writes==image_calls==0`、`assert next_context==adopted_path`；`late_second`：`expect(canContinueBeforeChoice).toBe(false)`、`expect(second.text()).toContain('完整答案')`。
- [x] 运行 `P(compare)`、`V(compare)`，预期单路错误影响另一侧或缺采用操作。
- [x] 选择两个不同模型并提示两路成本；只允许文本输出和只读工具，冻结同一上下文，两侧各有预算和检查点。合并事件统一编号，分别记录来源、用量和耗时；两侧结算后只发一个终态，全部失败不能采用，采用成功候选后方可续聊，取消传播至两侧。
- [x] 绿灯 `P(compare)`、`V(compare)`；验证单模型请求仍只有一次执行路径。

### T24 · 个性化与跨电脑恢复

**文件：** + `M/0011_preferences.py`、`B/auth/preferences.py`、`F/settings/{Preferences.vue,store.ts}`；~ `F/{theme.scss,chat/Workspace.vue,chat/Composer.vue,chat/Transcript.vue}`；测试 `P(preferences)`、`V(preferences)`。

**接口：** `GET/PATCH /api/preferences` → `preferences.py:save(scope: Scope, patch: PreferencePatch) -> Preferences`、`store.ts:hydrate(): Promise<void>`。

- [x] 写 `test_two_sessions`：`assert second_account_view!=saved and same_user_other_pc==saved`；`explicit_choice_wins`：`expect(activeModel).toBe(chat.model)`、`expect(submitsDuringComposition).toBe(0)`。
- [x] 运行 `P(preferences)`、`V(preferences)`，预期无法恢复个性化设置。
- [x] 账号级保存浅/深/系统、主题色、字号、宽度、气泡/文档、代码主题、Enter 或 Ctrl+Enter、自动滚动、面板、默认模型和强度；支持中文输入法，手动上滚不强制拉回。会话覆盖默认值；窄 PC 窗口先折叠辅助栏。
- [x] 绿灯 `P(preferences)`、`V(preferences)`。阶段门 08：在 1024×768 和 1440×900 电脑窗口演示三栏、长代码、对比、朗读和偏好重新登录，不做移动端验收。

**2026-12-21 阶段 08 本机验收：34/34。** 后端 253/253、前端 88/88，类型检查、生产构建、`0011_preferences` 隔离库重复升级和差异检查通过。Chrome 在 1440×900、1024×768 验证富文本、代码、两栏采用、刷新与追问；本机中文语音启动和停止事件通过，另一独立浏览器上下文恢复同账号偏好。双模型为离线替身，未实测付费模型。详见[第八课](../../learning/08.md)。

## 阶段 09 · 主管和六个专项子图

### T25 · 有权限边界的角色与主管调度

**文件：** + `B/agents/{roles,supervisor}.py`、`B/agents/specialists/{chat,search,rag,image,code,document}.py`；~ `B/{agents/tools,runs/stream,chat/service}.py`、`F/chat/Workspace.vue`；测试 `P(roles)`、`V(mode)`。

**接口：** T08 共享工具、T17、T20 → `roles.py:run_task(ctx: TaskContext, task: Task) -> TaskResult`；`Task(id,role,depends_on,instruction)`、`TaskResult(id,status,text,sources)`；`supervisor.py:run_multi(ctx: TaskContext, body: RunInput) -> AsyncIterator[Event]` 与 `run_single` 同形。

- [x] 写 `test_roles`：`assert roles=={'chat','search','rag','image','code','document'}`、`assert 'generate_image' not in code_tools`、`assert simple.delegations==0`；`fixed_mode`：`expect(defaultMode).toBe('single')`、`expect(canSwitchInPlace).toBe(false)`。
- [x] 运行 `P(roles)`、`V(mode)`，预期仅有单图。
- [x] 建六个独立子图：问答写作、检索网页、库内查证、受控绘图、代码静态分析、资料与媒体理解。主管校验任务 ID、依赖和角色白名单，能直答或拆分再汇总。只下发必要资料，不复制所有工具。运行入口按会话模式路由，显式新建或分支选图。
- [x] 绿灯 `P(roles)`、`V(mode)`；逐角色使用样例任务验证工具授权和结果出处。

### T26 · 受限并行、部分失败与对照

**文件：** + `B/agents/schedule.py`；~ `B/agents/{supervisor,budget}.py`、`F/runs/TracePanel.vue`；测试 `P(schedule)`、`V(subgraphs)`。

**接口：** T25 → `schedule.py:execute(ctx: TaskContext, tasks: list[Task]) -> dict[str,TaskResult]`。

- [x] 写 `test_parallel_budget`：`assert peak_readers==2 and write_overlap==0`、`assert starts['summary']>=ends['search']`、`assert tools<=6 and generations<=12`、`assert running_after_cancel==0`；`nested_trace`：`expect(shownTaskIds).toEqual(['docs','search','summary'])`。
- [x] 运行 `P(schedule)`、`V(subgraphs)`，预期没有并发或依赖校验。
- [x] 拒绝循环依赖及未知 ID，按依赖层并发最多两个只读子任务；写入串行，按 ID 合并而非完成顺序。失败仅跳过依赖它的必需步骤，保留独立结果，取消时清理在途子任务。面板按父任务展示耗时、引用及预算。
- [x] 绿灯 `P(schedule)`、`V(subgraphs)`。阶段门 09：在两个新会话以相同讲义、问题和模型分别演示单图、多图；比较节点、来源、耗时和实际报告用量，不承诺多图必然更优。

**2026-12-21 阶段 09 本机验收：20/20。** 后端 286/286、前端 91/91，类型检查、构建和 `0011_preferences` 隔离库结构检查通过。Chrome 以同一讲义、问题和离线模型验证单图/多图、搜索超时、刷新与分支。主管和子图按候选共享 6 次工具与 12 次生成上限，失效资料及记忆按依赖复核。未调用真实付费模型或搜索服务。详见[第九课](../../learning/09.md)。

## 阶段 10 · Redis、对象存储和部署

### T27 · 基础服务与故障回退

**文件：** + `deploy/compose.infra.yaml`、`B/infra/{cache,objects}.py`；~ `B/{config,auth/service,memory/context,runs/service,files/storage}.py`、`backend/.env.example`；另有隔离的 `deploy/{services.yaml,init_env.py,local.py,check_infra.py}`、`backend/scripts/stack_db.py`；测试 `P(infra)`。

**接口：** T03、T06、T14 → `cache.py:is_revoked(scope: Scope) -> bool`、`objects.py:MinioStorage` 实现 `Storage`；对象访问由后端类型和键选择适配器。

- [x] 写 `test_cache_down`：`assert revoked_status==401 and stale_memory not in recalled`、`assert downloaded==original and unauthorized_download==404`，分别覆盖本地键与 MinIO 键；`assert persistent_history_unchanged`。
- [x] 运行 `P(infra)`，预期没有第二套适配器。
- [x] 获许可后引入 Redis 与 MinIO 客户端。Compose 基础服务包含 MySQL、Redis、MinIO，使用独立测试卷、健康检查和回环端口。Redis 保存撤销、限流、短期缓存和取消信号；失效回查 MySQL，权限无法核实时拒绝，取消同时查询运行状态。对象桶私有，新写入可切换，旧键仍按原后端读取。
- [x] 绿灯 `P(infra)`；`docker compose -f deploy/compose.infra.yaml config -q` 退出 0。另获启动许可后用 `docker compose -f deploy/compose.infra.yaml up -d --wait`，验证本地前后端连基础服务、临时故障后权限不放宽。

### T28 · 完整 Compose 与迁移演练

**文件：** + `frontend/{Dockerfile,.dockerignore}`、`backend/{Dockerfile,.dockerignore}`、`deploy/{compose.yaml,web.conf}`、`backend/scripts/migrate_storage.py`、`deploy/{smoke.mjs,drill.py,compose.test.yaml,compose.media.yaml}`、`backend/scripts/smoke_app.py`、`backend/tests/demo_deploy.py`；~ `README.md`；测试 `P(migrate_storage)`。

**接口：** T27 `Storage` → `migrate_storage.py:copy_verified(key: str, source: Storage, target: Storage) -> bool`；完整部署沿用 `/api`、`/api/health` 和 SSE 格式。

- [x] 写 `test_verify_before_switch`：`assert corrupt_result is False and active_backend=='local'`、`assert first_hash==restored_hash and duplicate_copies==0`；冒烟脚本 `assert.equal(health.status,'ok')`、`assert.ok(firstDeltaAt<completedAt)`，使用本地测试流夹具，不调用付费模型。
- [x] 运行 `P(migrate_storage)`，预期缺校验复制器。
- [x] 锁文件构建前后端镜像，隔离构建上下文与秘密。Compose 复用基础服务，加应用、静态站点与同源反代，关闭 SSE 缓冲，持久卷保存数据库、对象、向量和普通附件，临时区独立。镜像内执行与本地一致的迁移，数据库就绪后才启动业务；保留不使用容器的开发命令。
- [x] 迁移按“备份 → 隔离库恢复 → 复制原件 → 校验 SHA-256 与数量 → 重建索引 → 切换指针”演练。校验不通过保留旧指针；回滚切回原数据库和对象引用，不自动删除旧卷或旧文件。测试流夹具只在测试配置注册，生产禁用。
- [x] 绿灯 `P(migrate_storage)`；`docker compose -f deploy/compose.yaml config -q` 预期退出 0。获许可后在隔离环境运行 `docker compose -f deploy/compose.yaml up -d --build --wait` 和 `node deploy/smoke.mjs --normal`；在独立测试覆盖配置下由 `drill.py` 调用 `node deploy/smoke.mjs`；重启本次测试栈后再次验证流式首段早于终态、普通历史与文件可读，临时记录不恢复。阶段门 10：演示三种启动方式、备份和回滚；不执行公网部署。

**阶段 10 本机验收（2026-12-21）：** T27.01–09、T28.01–09 已通过。使用独立容器库和合成账号，Chrome 覆盖三种运行方式。备份恢复逐表核对 19 张表及原件，重建后发起新查询验证引用；重复迁移不重写，回滚后两套原件仍可读。详见[第十课](../../learning/10.md)。仅本机演练，不代表真实模型或公网环境已验收。

## 交付核对

| 设计条目 | 任务检查点 |
| --- | --- |
| 01–05 前端、11 事件流 | T01–02、T04、T07、T21–24 |
| 06–10 数据、上传和后期基础设施 | T03–04、T12、T14–17、T27–28 |
| 12–14 模型、思考、自动搜索 | T05–09、T18、T20 |
| 15–16 记忆和全类型资料 | T10–12、T14–20 |
| 17–19 会话、消息、个性化 | T10–13、T20–24 |
| 20 两种图和混合分工 | T08–09、T25–26 |
| 21–22 渐进式部署和教学 | T01–02、T27–28；每阶段门、对应编号教材和复盘 |

**执行交接：** 保留用户已选教学方式 B，由同一会话逐项实现。计划通过后先交付第 01 阶段课前讲解、现实环境核查、文件和安装清单，单独等待用户确认再执行；不把后续阶段一并启动。
