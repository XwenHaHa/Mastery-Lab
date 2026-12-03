# Mastery Lab 火山引擎部署方案

> **建议：先部署个人私有版。** 目前的服务器配置可以作为试运行起点，但承载能力需在部署后实测。项目仍按单用户设计，没有云端账号和用户数据隔离，不应直接面向公众开放。本文第 1–5 节是部署设计与验收清单；**实际部署记录见第 6 节（2026-12-02 已上线）**。

## 1. 服务器现状与运行边界

| 资源 | 当前状态 | 部署策略 |
| --- | --- | --- |
| CPU | 2 vCPU | FastAPI 先启用一个 Uvicorn worker；初期避免同时导入多份大教材。 |
| 内存 | 3.9 GiB，已用 2210 M，可用 1708 M | 不在服务器构建前端。部署前记录现有服务的内存，部署后测空闲和教材导入峰值。 |
| Swap | 2 GiB，已用 110 M | 不把 swap 视为可用内存；若持续发生换页、响应变慢或出现 OOM，先排查现有服务与导入负载，仍不足再考虑升级至 8 GiB。 |
| 系统盘 | 40 G，已用 15 G，可用 23 G（按当前报告） | 初期可以使用本机磁盘；定期检查教材、提取素材、日志和备份的增长。备份应另存至服务器之外。 |

AI 推理通过外部 OpenAI 兼容 API 完成，此方案不在服务器部署模型，不需要 GPU。先验证服务器能访问所选模型 API，再验收流式教学和图片理解等依赖模型的能力。

## 2. 推荐部署拓扑

```text
浏览器 → 私有访问入口（VPN，或个人测试时使用 SSH 隧道）
           └─ Caddy
              ├─ 站点和页面路由 → Vue/Vite 静态文件 dist/
              └─ /api/* → FastAPI 127.0.0.1:8000（systemd，单 worker）
                            ├─ SQLite、教材、素材 → /var/lib/mastery-lab
                            └─ AI 请求 → 外部模型 API
```

- **运行方式**：假设服务器为 Linux；优先沿用仍受支持的 Linux 发行版，不必为部署重装系统。首版使用 Python 虚拟环境、`systemd` 和 Caddy，无需 Docker。若当前服务器已运行反向代理，先确认端口和现有站点，优先评估复用，不抢占 `80` / `443`。
- **前端**：在开发机或 CI 执行 `npm run build`，将 `apps/web/dist/` 上传至静态站点目录。为 Vue 页面配置 `index.html` 回退，保持 `/api/*` 独立转发并保留原始路径，不经过回退规则。
- **后端**：使用独立的非 root 用户运行，监听 `127.0.0.1:8000`。由 `systemd` 管理启动、重启和日志，不使用开发模式的 `--reload`。
- **目录**：代码与虚拟环境可放在 `/opt/mastery-lab`，设置 `MASTERY_LAB_DATA_DIR=/var/lib/mastery-lab`。持久化目录不放进静态站点或随发布覆盖。
- **网络**：火山引擎安全组与主机防火墙都不对公网放行 `8000`、`5173`；SSH 尽量限制来源。个人私有版不必开放公网 `80` / `443`。若使用公网域名和 HTTPS，先配置 DNS 和证书验证，再用访问控制保护站点与全部 API；HTTPS 不等于身份认证。

## 3. 部署前需要处理的项目差异

1. **保护整站和 API**。项目没有用户登录、授权及数据隔离。私测阶段只允许可信人员访问，不单独放开模型配置、文件导入或课程 API；Swagger 和 OpenAPI 同样不应对公网裸露。若未来对公众开放，先补齐身份认证、数据隔离、管理权限与限流。
2. **修正前端本机地址**。[设置页](../apps/web/src/views/SettingsView.vue) 的 Swagger 链接仍指向 `127.0.0.1:8000`，并展示固定的本地端口。远程访问时这些地址会指向访问者自己的电脑。部署前应改为同源地址，或隐藏未通过私有入口提供的文档链接。[API 客户端](../apps/web/src/api/client.ts) 默认已使用相对路径 `/api/v1`。
3. **验证教学流式响应与文件上传**。检查代理不会把流式输出攒到结束才返回；确认上传请求大小及超时设置满足项目导入限制。使用实际教材和真实模型做验收，而不是只检查健康接口。
4. **重新录入 Windows 模型密钥**。[密钥存储实现](../apps/api/app/core/security.py) 在 Windows 使用 DPAPI，在 Linux 使用 Fernet。Windows 的 DPAPI 密文不能在 Linux 解密；迁移已有课程和学习记录后，应在服务器重新填写 API Key。Linux 的 `secrets/master.key` 应仅对服务账户可读，连同数据库和素材做加密异地备份。不要把密钥放进仓库或前端产物。

## 4. 实施顺序

1. 确认服务器系统、CPU 架构、可用端口、是否已有反向代理，以及私有访问方式；记录现有内存、swap 和磁盘基线。
2. 建立独立服务账户和持久化目录。先用空数据部署，不直接覆盖或迁移正在使用的数据库。
3. 改正本机地址后构建并上传前端产物。安装后端依赖，以 `systemd` 启动单 worker，再配置反向代理与访问限制。
4. 完成下面的上线验收。根据典型教材导入和教学对话的实测结果，决定是否需要升级内存。
5. 如需迁移，先在独立目录测试课程、素材与历史记录恢复，再迁入正式目录，并重新填写 Windows DPAPI 模型配置的 API Key。

## 5. 验收与备份

- [x] 私有入口能访问首页，直接刷新课程等页面时不会返回 404。（已验收：`/`、`/settings`、`/dashboard`、`/courses/<uuid>` 均 200。）
- [ ] `/api/v1/health` 同源访问正常；未授权人员不能访问站点或 API，公网不能直接连接 `8000` / `5173`。（部分验收：同源 200、`8000` 公网不可达；但按需求已关闭 nginx Basic Auth，站点与 API 目前公网可直接访问，待应用内登录补齐后才能勾选。）
- [ ] 模型配置可以保存，真实模型连接成功，教学回复逐步输出而不是结束后一次显示。
- [ ] 用代表性的 PDF、DOCX 或 PPTX 实测导入和素材预览，记录导入期间的内存、swap 活动与磁盘增长。
- [x] 重启服务后，课程、学习进度、素材与模型配置仍可使用。（已验收：`systemctl restart` 前后数据不变，健康检查仍 200。）
- [ ] 完成一次异地备份和独立目录恢复演练。停服备份时保留完整持久化数据；在线备份时通过 SQLite Backup API 获取一致的数据库快照，并协调素材与密钥的备份时点。SQLite 使用 WAL 模式，运行时不要只复制 `.db` 文件。

项目当前边界和本地启动方式见 [README](../README.md)。

| 项 | 值 |
| --- | --- |
| 公网 IP | `101.96.208.101` |
| SSH | `root` / 密码 **`Wen12345`**（实测可登） |
| Host key | `SHA256:AzIWwoV7FkgVHJNLyEl+viLhwOxW31770rNfptDwhc0` |
| Web Basic（nginx） | `admin` / 密码 **`Wen1234567`**（2026-10-16 改过；旧 `Wen12345` 已 401） |
| 本机工具 | `e:\stock_analysis\.deploy\plink.exe` / `pscp.exe`（均带 `-hostkey ... -batch`） |

## 6. 实施记录（2026-12-02 已上线）

| 项 | 实际值 |
| --- | --- |
| 访问入口 | `http://101.96.208.101:8099`（nginx，当前**未启用** Basic Auth） |
| nginx 站点 | `/etc/nginx/conf.d/mastery-lab.conf`：静态 dist + `/api`、`/docs`、`/redoc`、`/openapi.json` 反代 `127.0.0.1:8000`，关闭缓冲以支持流式 |
| 后端服务 | `mastery-lab.service`（`User=mastery`，uvicorn 单 worker，`Restart=always`，`ProtectSystem=full`，enabled） |
| 代码与产物 | `/opt/mastery-lab/apps/api`（含 `.venv`，Python 3.12.3）、`/opt/mastery-lab/apps/web/dist` |
| 持久化数据 | `/var/lib/mastery-lab`（`mastery:mastery 750`，SQLite WAL + courses/materials/uploads/secrets） |
| CI | Jenkins 任务 `mastery-lab`（freestyle，`*/main`，保留最近 10 次构建）；代码来源是**本地裸镜像** `/opt/mirror/mastery-lab.git`，不再每次直连 GitHub |

**访问控制现状**：按需求关闭了 nginx Basic Auth（`mastery-lab.conf` 里 `auth_basic` 两行已注释，配置备份在 `/etc/nginx/conf.d/mastery-lab.conf.bak_basicauth`），原因是浏览器 Basic Auth 弹窗体验差。后续在应用内做登录；**在登录完成前，站点与全部 API 对公网可读写**（可改模型配置、导入教材），如担心被扫描可先恢复 Basic Auth 或把安全组来源限制为本机 IP。

**端口放行需要两处**：火山引擎安全组入方向 TCP `8099`，以及服务器本机 `ufw`（默认 `deny incoming`）。已执行 `ufw allow 8099/tcp comment 'Mastery Lab'`，缺任一层都会表现为 `ERR_CONNECTION_TIMED_OUT`。

**代码来源与网络问题**：这台机器直连 GitHub 很不稳定（实测同一小时内：连接 0.06 s 成功，也会出现连接 134 s 超时；`git clone --depth 1` 7.3 MB 用了 423 秒）。令牌只能解决鉴权、解决不了网络，因此改为：

- `/usr/local/bin/mastery-lab-mirror.sh` 把仓库同步成本地裸镜像 `/opt/mirror/mastery-lab.git`；先用 `ls-remote` 判断远端是否变化（通常 1–3 秒直接返回），需要拉取时每次 fetch 有硬超时（连接阶段可能挂住，`http.lowSpeedTime` 只对传输阶段生效），失败保留旧镜像。
- `mastery-lab-mirror.timer` 每 5 分钟刷新一次；构建内用更紧的预算（探测 10 s、2 次拉取各 60 s），失败则用现有镜像继续构建。
- Jenkins 的 SCM 指向 `file:///opt/mirror/mastery-lab.git`（浅克隆 + 不打标签），本地检出 0.14 秒；“变更记录”仍按镜像里的提交正常显示。

**Jenkins 构建步骤**（分支 `main`，每步带时间戳便于排障）：

0. 刷新本地镜像并把工作区对齐到最新 `main`，打印本次构建的提交。
1. `apps/web`：按需 `npm install -g pnpm@10` → `pnpm install --frozen-lockfile` → `pnpm run build`（含 `vue-tsc --noEmit`）。
2. `apps/api`：`python3 -m venv` → `pip install -r requirements.txt`。
3. `rsync` 代码与 `dist` 到 `/opt/mastery-lab`，修正属主与权限。
4. `systemctl restart mastery-lab`，最多等 40 秒健康检查。
5. 站点自检（当前期望 200，Basic Auth 已关闭）。
6. 打印健康 JSON 与后端状态。

实测一次完整构建：镜像刷新 87 秒（网络不好时最坏情形）+ 前端 22 秒 + 依赖 4 秒（已缓存）+ 发布重启 3 秒；网络正常时镜像刷新 1 秒。

已知环境坑（已固化进任务脚本）：服务器默认 pip 源 `mirrors.ivolces.com` 缺 `Pillow==13.0.0`（改用清华镜像，官方 PyPI 在服务器上会挂住）；服务器无 `pnpm`（锁文件为 v9）；构建 #2 就是纯粹因 GitHub 连接超时而失败，与代码无关。

**已验证**：前端构建通过；后端依赖按锁定版本安装；服务 `active`（RSS ≈110 MB，单进程）；`/api/v1/health` 返回 `status:"ok"`、`secretScheme:"fernet-local-key"`；SQLite WAL、25 张表、`schema_version=12`；深链 `/`、`/settings`、`/dashboard`、`/courses/<uuid>` 均 200；静态资源 200；`8000` 仅监听回环；重启后数据与健康状态不变；Jenkins 构建 #1 `Finished: SUCCESS`。

**仍未完成**：

1. 应用内登录/鉴权（当前公网无鉴权）。
2. 模型配置需在服务器重新填写（Linux 用 Fernet，Windows DPAPI 密文无法解密），当前模型列表为空。
3. 真实模型连接、流式教学、教材导入未验收。
4. 异地备份与恢复演练未执行。
### 6.1 Jenkins 检出来源（踩过的坑）

Jenkins 的 git 插件默认**拒绝从本地目录/file:// 检出**，构建 #3 就是因此失败：

```text
ERROR: Checkout of Git remote 'file:///opt/mirror/mastery-lab.git' aborted because it
references a local directory, which may be insecure. You can allow local checkouts anyway
by setting the system property 'hudson.plugins.git.GitSCM.ALLOW_LOCAL_CHECKOUT' to true.
```

处理方式：不在 Jenkins 里开这个系统属性，而是让镜像通过本机 `git://` 协议对外提供，插件把它当普通远端：

| 项 | 值 |
| --- | --- |
| 服务 | `git-daemon-mastery.service`（enabled，`Restart=always`） |
| 监听 | `127.0.0.1:9418`（仅回环，公网不可达） |
| 命令 | `git daemon --base-path=/opt/mirror --export-all --enable=upload-pack /opt/mirror` |
| 任务 SCM | `git://127.0.0.1:9418/mastery-lab.git`，分支 `*/main`，浅克隆（depth 1）+ 不打标签 |

注意 `--strict-paths` 不能加：它只允许精确匹配的仓库路径，会把 `/mastery-lab.git` 挡成 “no such repository”。

实测：`git clone --depth 1 git://127.0.0.1:9418/mastery-lab.git` 成功；一次完整构建 27 秒（第 0 步镜像刷新 1 秒 + 前端 21 秒 + 依赖与发布 5 秒）。
### 6.2 首次初始化令牌（应用内登录）

应用（`b1ee366` 起）用邀请制登录，首次需要在页面上创建管理员，令牌从**后端进程的环境变量** `MASTERY_LAB_AUTH_SETUP_TOKEN` 读取（`apps/api/app/core/config.py` 的 `auth_setup_token`，pydantic 前缀 `MASTERY_LAB_`，长度 32–256）。

容易踩的坑：写在 **Jenkins 构建脚本**里的 `MASTERY_LAB_AUTH_SETUP_TOKEN=...` 只对那一次构建的 shell 生效，`mastery-lab.service` 起的后端进程看不到，页面仍显示「初始化暂不可用」。正确做法是放进 systemd 单元：

| 项 | 值 |
| --- | --- |
| 环境文件 | `/etc/mastery-lab/setup-token.env`（`root:root 600`，内容 `MASTERY_LAB_AUTH_SETUP_TOKEN=<64 位 hex>`） |
| drop-in | `/etc/systemd/system/mastery-lab.service.d/auth-setup.conf` → `EnvironmentFile=-/etc/mastery-lab/setup-token.env` |
| 生效方式 | `systemctl daemon-reload && systemctl restart mastery-lab` |
| 自检 | `curl -s http://127.0.0.1:8000/api/v1/auth/setup-status`，应返回 `{"setupRequired":true,"setupEnabled":true}` |

创建完首个管理员后，`setupRequired` 变为 `false`，初始化入口自动关闭；此时可以删除该环境文件并重启服务。令牌不要写进 Jenkins 任务脚本或仓库（会出现在构建配置与控制台输出里）。
