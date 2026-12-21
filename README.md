# Agent 聊天助手

面向 PC 的中文聊天助手教学项目。已实现注册、登录、私有会话、模型选择、流式回答、停止、刷新恢复和手动重试。**目前仅通过离线模型验证，真实服务未核验，示例配置会禁用发送。** 普通会话支持历史搜索、分支、版本切换、回收站及 Markdown、PDF、JSON 导出。临时对话刷新后不恢复，长期记忆只在用户主动保存后写入。参见[第一阶段教材](docs/learning/01.md)、[第二阶段教材](docs/learning/02.md)、[第三阶段教材](docs/learning/03.md)、[第四阶段：单智能体与搜索](docs/learning/04.md)、[第五阶段：会话与记忆](docs/learning/05.md)和[逐步测试清单](docs/superpowers/plans/2026-12-18-agent-chat-steps.md)。

阶段 04 增加自主工具决策、Tavily 搜索、网页引用与执行详情，不设联网开关。搜索只发送本轮问题中经本地筛选的公开词。模型决策和搜索均可能产生费用；`TAVILY_API_KEY` 只在后端配置。**本机 Chrome 联调已通过，使用的是离线模型与搜索替身，未验证真实供应商服务。**

## 知舟：当前版本与第十阶段启动入口

第六至九阶段增加了[文件与知识库](docs/learning/06.md)、[本地多模态处理](docs/learning/07.md)、[双模型与偏好](docs/learning/08.md)和[多智能体](docs/learning/09.md)。第十阶段提供三种**互相独立**的运行方式。容器不会自动导入原有开发数据，三种方式下的账号不通用。仅供本机学习，未配置已核验模型时可以注册、登录、查看历史和管理文件，不能据此认为云端模型已接通。

**推荐首次在空白隔离环境体验**：从仓库根目录启动 Docker Desktop（Linux 容器），仅第一次生成 `deploy/.env`。如果此文件已存在，跳过第一条命令，切勿重新生成或提交。Docker 不在 PATH 时，Windows PowerShell 可先执行 `$env:Path = "$env:ProgramFiles\Docker\Docker\resources\bin;$env:Path"`，仅当前终端生效。

```bash
python deploy/init_env.py
docker compose -f deploy/compose.yaml config -q
docker compose -f deploy/compose.yaml up -d --build --wait
node deploy/smoke.mjs --normal
```

打开 <http://127.0.0.1:18080/>。停止但保留数据：`docker compose -f deploy/compose.yaml stop`。只有 Web 端口发布至回环地址。常规配置下测试流应返回 404。MinIO 为固定摘要的 Bitnami 归档版本，**不是公网生产配置**。语音模型不打进镜像，另见[第十课：三种模式、容器、恢复与回滚](docs/learning/10.md)。

**只容器化基础服务**：先准备后端依赖及前端构建产物，保留同一份 `deploy/.env`。

```bash
uv sync --locked --directory backend
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend run build
docker compose -f deploy/compose.infra.yaml up -d --wait
uv run --locked --directory backend python ../deploy/local.py --migrate
uv run --locked --directory backend python ../deploy/local.py
```

打开 <http://127.0.0.1:18173/>。本机 FastAPI 同源提供构建好的前端与 API。退出时按 Ctrl+C，再执行 `docker compose -f deploy/compose.infra.yaml stop`。`--migrate` 只用于此独立容器库。

**纯本机开发**：继续使用以下 Windows 工作流。当前完整功能需要 `0011_preferences`；旧库先备份并按[第六课](docs/learning/06.md)、[第七课](docs/learning/07.md)、[第八课](docs/learning/08.md)分别审阅增量迁移。不可将下方早期初始化 SQL 当成最新完整表结构，也不可对已有库重新初始化。

## 首次使用：初始化开发库

1. 启动本机 MySQL 8。配置 `backend/.env`（字段参考 `.env.example`）。使用 `agent_dev` 连接 `agent_chat`，使用 `agent_test` 连接 `agent_chat_test`；不要分享密码、JWT 密钥或配置文件。
2. **仅在 `agent_chat` 为空时**，通过 Navicat 的管理员连接打开并执行一次 [02-init.sql](docs/learning/02-init.sql)。不要在测试库执行，不要重复导入，不需要给应用账号提升权限。若库已有表，先核对迁移版本并备份，不运行此初始化脚本。
3. 第二课的初始化脚本只到 `0002_chats`。要使用第三阶段的消息功能，先按[第三课](docs/learning/03.md)备份并核对开发库版本，由管理员审阅 `0002_chats` 到 `0003_runs` 的增量 SQL，切勿重复初始化。
4. **第五阶段代码需要 `0006_memories`。** 开发库确认已到 `0003_runs` 后，按[第五课](docs/learning/05.md)备份、生成并审阅三步增量 SQL。不要把开发库地址填到测试配置里。
5. 测试库单独执行 `uv run --directory backend alembic upgrade head`。这个命令不会给开发库建表。只做手动开发体验时可跳过测试库操作。

## 启动前后端

以下命令从 `deepseek` 根目录执行。如果终端当前在 `backend`，先执行 `cd ..`。实测环境：Node.js 24.18.0、pnpm 12.30.1、Python 3.12.13、uv 0.12.3。

首次在新电脑上运行或锁文件变化时，先恢复依赖：

```bash
uv sync --locked --directory backend
pnpm --dir frontend install --frozen-lockfile
```

终端一（后端）：

```bash
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000
```

终端二（前端）：

```bash
pnpm --dir frontend dev
```

打开 <http://127.0.0.1:5173/>，未登录时进入登录页。先注册，再用刚注册的账号登录；点击「新建对话」即可创建私有会话。右上角显示「服务已连接」，点击旁边的刷新图标可重新检查连接。两个服务都只监听本机；用完在两个终端分别按 Ctrl+C。

## T02 测试与构建

```bash
pnpm --dir frontend exec vitest run tests/shell.spec.ts -t '^t02_04 '
pnpm --dir frontend exec vitest run
pnpm --dir frontend run build
```

上面依次是重试测试、全部前端测试、类型检查及生产构建。组件测试无需启动后端；实际代理验证需要两个服务都启动。

## T01 后端环境

仅做健康检查时需要 uv 和 Python 3.12，不需要 MySQL、Docker 或任何 API Key。完整后端测试需要已迁移的独立测试库。

```bash
uv python list --only-installed
uv sync --directory backend
```

如果缺少 Python 3.12，可先运行 `uv python install 3.12`。`uv sync` 根据 `backend/pyproject.toml` 同步运行和开发依赖，首次成功后生成 `backend/uv.lock` 和 `backend/.venv/`。项目的真实密钥不得写入示例或提交。

## T01 测试

先确认单条用例能发现待实现的行为，再实现并运行回归：

```bash
uv run --directory backend pytest -q tests/test_health.py::test_t01_02
uv run --directory backend pytest -q tests/test_health.py::test_t01_03
uv run --directory backend pytest -q tests/test_health.py::test_t01_04
uv run --directory backend pytest -q
```

测试覆盖无密钥启动、健康接口响应和敏感信息泄漏。缺少依赖或解释器不是有效的功能测试结果。

## T01 请求路径

本次验证版本：Python 3.12.13、uv 0.12.3、FastAPI 0.168.3、Uvicorn 0.58.0。用 `uv sync --locked --directory backend` 按已生成的锁文件恢复环境。

1. `app.main:app` 中的 `app.main` 指向 `backend/app/main.py`，冒号后的 `app` 是 Uvicorn 要加载的 FastAPI 实例。
2. `create_app()` 调用 `load_settings()`，注册路由并返回应用。每条测试可以用独立的配置重新创建应用。未设置模型密钥时也能启动。
3. 浏览器请求 `GET /api/health`，FastAPI 调用 `health_check()` 并将返回的字典序列化为 JSON。此接口不检查数据库和模型是否可用。
4. 自动化测试通过 HTTPX 的 `ASGITransport` 将请求直接传给应用，不启动端口；本机联调则额外验证 Uvicorn、监听地址和实际 HTTP 响应。

## 本机联调

```bash
uv run --directory backend uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

在另一个终端执行 `curl -fsS http://127.0.0.1:8000/api/health`，期望响应为 `{"status":"ok"}`。健康检查只验证后端进程，不代表数据库或外部模型可用。可通过 `http://127.0.0.1:8000/docs` 查看接口文档。前台启动时按 Ctrl+C 停止。
