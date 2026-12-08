# 内容看板统计接口（Podcast Content Dashboard Stats API）

会员空间平台「创始人播客栏目」工作台内容看板使用的三个只读统计接口。数据来自收听日汇总、来源日汇总、留存分段、转化归因、订阅记录与节目流转日志；接口本身**不写库**。

- 技术栈：Python 3.11 / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16
- 接口前缀：`/api/admin/podcast/stats`
- 交付物：三个接口、Alembic 迁移、OpenAPI 文档（`docs/openapi.json`，运行时也可访问 `/docs`）、接口测试、真实运行日志（`docs/checks/`）

## 1. 运行环境与安装

需要 Python 3.11+ 与 PostgreSQL 16。代码不依赖任何外部 SDK，也不会向境外发送数据。

```bash
python -m venv .venv
```

激活虚拟环境后安装依赖：

```bash
pip install -r requirements.txt
```

配置只从环境变量读取，仓库里没有任何连接串或口令：

| 变量 | 必填 | 说明 |
| --- | --- | --- |
| `PODCAST_DATABASE_URL` | 是 | 由部署环境注入的 SQLAlchemy URL（驱动、账号、口令、主机、端口、库名），仓库内不保存任何连接串 |
| `PODCAST_DB_SCHEMA` | 否 | 目标 schema，默认 `podcast_stats`；迁移与接口都只在这个 schema 内建表、查询 |
| `PODCAST_AUTH_MODE` | 否 | `production`（默认）或 `dev`。生产模式必须验证网关注入的签名；`dev` 仅供本机联调，启动时打印 WARN |
| `PODCAST_GATEWAY_SECRET` | 生产必填 | 网关与统计服务共享的 HMAC 密钥，至少 16 字符；未设置时生产模式**启动即失败**（fail closed） |

PowerShell 示例（值按实际环境替换）：

```powershell
$env:PODCAST_DATABASE_URL = $env:PROJECT_DB_URL   # 由部署环境提供
$env:PODCAST_DB_SCHEMA = 'podcast_stats'
```

> 说明：连接串里的口令若含 `#` 等字符需按 URL 规则转义（如 `%23`）。连接建立后 `search_path` 只包含 `PODCAST_DB_SCHEMA`，避免同一实例上其他项目的同名对象（例如 `alembic_version`）干扰本服务。

## 2. 迁移与启动

```bash
alembic upgrade head
uvicorn app.main:app --port 8000
```

迁移会在目标 schema 内创建 8 张表：`podcast_columns`、`podcast_episodes`、`podcast_listen_daily`、`podcast_listen_source_daily`、`podcast_retention_buckets`、`podcast_conversions`、`podcast_subscriptions`、`podcast_workflow_logs`。所有业务表都带 `id`(UUID)/`org_id`/`site_id`/`created_at`/`created_by`/`updated_at`/`deleted_at`，查询一律附加 `deleted_at IS NULL`。

启动后可访问 `/docs` 查看交互式 OpenAPI；`GET /healthz` 返回 `{"status":"ok"}`。

## 3. 身份、签名与数据范围（S2-IAM 对接点）

本服务不实现登录，只消费网关代理后的身份头。**生产模式默认验签**，裸头无法自称角色：

| 头 | 含义 |
| --- | --- |
| `X-Org-Id` | 组织 UUID，作为数据范围过滤条件 |
| `X-User-Id` | 调用者 UUID |
| `X-User-Role` | `podcast_viewer` / `podcast_editor` / `podcast_admin` / `org_admin` |
| `X-Gateway-Timestamp` | Unix 秒，或 ISO-8601 时刻；无时区标记的 ISO 按 UTC 解释，带时区的换算到 UTC；与服务器时间偏差超过 300 秒即拒绝 |
| `X-Gateway-Signature` | `HMAC-SHA256(secret, f"{len(method)}:{method}\n{len(path)}:{path}\n{timestamp}\n{body_sha256}\n{len(org)}:{org}\n{len(user)}:{user}\n{len(role)}:{role}")` 的小写十六进制；绑定方法、路径与请求体摘要，长度前缀避免字段内含换行时的拼接歧义。本服务全是 GET，`body_sha256` 为空体摘要 |

角色等级 `podcast_viewer=10 < podcast_editor=20 < podcast_admin=30 < org_admin=40`，三个接口都要求 ≥ `podcast_viewer`。实现见 `app/security.py` 与 `app/deps.py` 的 `get_principal()`：缺少身份头返回 401 `missing_credentials`；签名缺失、伪造、角色被改写、**签名从另一个路径重放**或时间戳无法解析返回 401 `invalid_signature`（缺签名单独为 `missing_signature`）；时间戳过期返回 401 `signature_expired`；未知角色或等级不足返回 403。

- `PODCAST_AUTH_MODE=production`（默认）：必须同时给出 `PODCAST_GATEWAY_SECRET` 与两个签名头。缺少 secret 时 `create_app()` 的 lifespan 直接抛 `RuntimeError`，进程不会以“无鉴权”状态启动。
- `PODCAST_AUTH_MODE=dev`：仅本机联调时接受裸头，启动时打印一行 WARN。测试夹具通过 `tests/conftest.py` 的 `os.environ.setdefault("PODCAST_AUTH_MODE", "dev")` 显式降级，**不代表生产默认**。
- 这是本单与 S2-IAM 网关的**对接契约**（不替代 IAM，也不引入第三方鉴权库）：网关转发时注入两个签名头，服务侧用标准库 `hmac`/`hashlib` 复算。选择标准库的原因是私有化部署、无外网依赖，符合「不得引入向境外发送数据的第三方 SDK」。
- 正式接入时把 `app/security.py` 中的验签换成 IAM 的 token 校验即可，`Principal(org_id, user_id, role)`、路由与接口契约不变。网关 secret 由部署环境注入，仓库内没有任何密钥字面量。

## 4. 接口

### 4.1 `GET /api/admin/podcast/stats/overview`

参数：`from`、`to`（闭区间，`YYYY-MM-DD`）、`column`（可选，栏目 slug；不传表示本组织全部栏目）。

返回：

- `totals`：播放数、独立听众、收听总时长、平均完播率、新增订阅、对接请求数
- `previous`：与当前区间**等长**的上一区间（`to = from - 1 天`，天数相同，可能跨月，这是相对「上一自然月」更稳定的口径）及其汇总
- `comparison`：逐指标 `current` / `previous` / `delta` / `change_pct`；上一区间为 0 时 `change_pct` 为 `null`
- `trend`：区间内每一天一个点，没有数据的日期补 0
- `production_cycle`：区间内已发布节目的 `cycle_days` 中位数、最大值、样本数、已发布期数、缺日志期数

指标口径（与 `app/services/stats.py` 顶部注释一致）：

| 指标 | 口径 |
| --- | --- |
| 播放数 | `SUM(listen_daily.plays)` |
| 独立听众 | `SUM(listen_daily.unique_listeners)`。源表是日汇总，只能在日内去重后相加，不能再跨日去重 |
| 收听总时长 | `SUM(listen_daily.listen_seconds)`，单位秒 |
| 平均完播率 | `SUM(completed_plays) / SUM(plays)`，按播放量加权，百分比保留 2 位；分母为 0 时返回 0.0 |
| 新增订阅 | 区间内 `subscriptions` 行数（按 `subscribed_at` 日期） |
| 对接请求数 | 区间内 `conversions.conversion_type='intro_request'` 的行数，直接与辅助归因都计入 |
| 环比 | `(current - previous) / previous * 100`，保留 2 位；完播率用接口返回的 2 位值参与计算，保证看板数字自洽 |

### 4.2 `GET /api/admin/podcast/stats/episodes`

参数：`from`、`to`、`column`、`sort`（`plays` / `completion_rate` / `intro_requests`，默认 `plays`）、`page`（从 1 开始）、`page_size`（默认 20，上限 100）。

返回区间内有播放记录的已发布节目排行：`rank`、`episode_id`、标题、发布时间、播放数、独立听众、收听总时长、完播率、对接请求数、`cycle_days`，以及 `total` / `total_pages` / 区间汇总 `totals`。排序统一降序，同分按 `episode_id` 升序，保证翻页稳定。

### 4.3 `GET /api/admin/podcast/stats/episodes/{id}`

参数：**没有 `from`/`to`**；只有可选的 `start`、`end`（`YYYY-MM-DD`）。缺省窗口为「该期发布日 → 今天（UTC）」，窗口只影响按天序列长度，不影响来源分布。`start > end` 返回 422 `invalid_window`。

返回该期节目的按天序列、来源分布、固定 10 档留存分段（`bucket` 1..10，`rate_pct = listeners / 区间播放数`）、直接/辅助对接请求计数，以及节目元信息与 `cycle_days`。

- `source_distribution`：来源分布字段，形如 `{"mini_program": 130, "official_account": 40}`，按该期全量播放量统计，与 `start`/`end` 无关；`from` 在本接口中不存在，不是参数，不存在「日期起点 vs 来源分布」的同名冲突。
- `sources`：同一来源分布的明细数组（含 `plays` 与 `share_pct`，按播放量倒序）。
- 跨组织或已软删的节目返回 404，路径参数不是 UUID 返回 422。

### 4.4 制作周期 `cycle_days`

对每一期节目取流转日志中 `action='stage_change'`、`to_stage='editing'`、未软删的**最早**一条 `created_at`，`cycle_days = published_at::date - 该时间::date`。中位数由 PostgreSQL 的 `percentile_cont(0.5) WITHIN GROUP` 计算，最大值与样本数由同一条 SQL 的 `max()`、`count()` 给出，缺日志期数由 `count(*) FILTER (WHERE cycle_days IS NULL)` 给出；`app/services/metrics.py` 的同名纯函数只作为离线复算器，`tests/test_cycle_sql.py` 断言两者一致。因此：

- 后续再次回到 `editing` 不会重置起点；
- 只有 `recording` 等其它迁移的节目视为缺少录制完成时间，不计入样本（`missing_stage_log` 计数）；
- 日志晚于发布时间产生的负周期不计入中位数与最大值。

### 4.5 区间与错误码

`from`、`to` 为闭区间，`days = (to - from).days + 1`；`days > 366` 返回 422（`code=range_too_long`，附 `max_days` 与 `requested_days`），正好 366 天允许。`from > to` 返回 422（`invalid_range`）。其它 422：`unknown_column`、`invalid_sort`、`invalid_page`、`invalid_page_size`、单期明细的 `invalid_window`（`start > end`），以及 FastAPI 对非法日期/UUID 的标准 422。

```json
{ "detail": { "code": "range_too_long", "max_days": 366, "requested_days": 367 } }
```

## 5. 测试

复现有两条路径，互不替代。

### 5.1 离线路径（不需要数据库）

`app/services/metrics.py` 把口径与排序规则收敛为纯函数（完播率、上一等长区间、`change_pct`、趋势补零、周期中位数/最大值/缺日志计数、排行同分稳定序），只依赖标准库。安装依赖后：

```bash
python scripts/offline_check.py
```

该命令依次运行 `tests/test_logic_offline.py`（12 条纯口径用例）与 `tests/test_endpoints_offline.py`（7 条接口级用例：用 FastAPI 依赖覆盖把 DB 会话替换为固定行集，经真实路由验证状态码、响应结构、补零、排序、同分稳定序、分页、10 档留存与 404/401/403/422），在没有设置任何 `PODCAST_DATABASE_URL` 时也会全绿，并打印 `SUMMARY` 与 `EXIT`。

分工：离线路径证明**路由形状、状态码、口径函数、排序与分页**；SQL 聚合语义（`percentile_cont`、`date_trunc`、软删与跨组织过滤）由 5.2 的 PG16 全量路径证明。离线用例不声称覆盖 SQL 本身。

### 5.2 全量路径（按技术约定使用 PostgreSQL 16）

测试直接跑真实 PostgreSQL 16（不用 SQLite，不 mock 聚合），覆盖迁移、软删过滤、跨组织隔离、签名边界与边界值。连接串只从 `PODCAST_DATABASE_URL` 读取：

```bash
alembic upgrade head
python -m pytest -q
```

本项目**不提供 SQLite 回退**：买方技术约定就是 PostgreSQL 16，聚合语义（`date` 截断、`SUM`/`COUNT`、NULL 处理）需要真实引擎验证；离线路径只保证口径可独立复算，DB 层由上面的 PG16 用例覆盖。

预期：`62 passed`，退出码 0。用例分布：

| 文件 | 覆盖 |
| --- | --- |
| `tests/test_overview.py` | AC1 汇总手工求和、趋势补零、上一区间与环比、加权完播率、AC3 周期中位数、栏目过滤、AC2 366/367 天边界、401/403 |
| `tests/test_episodes.py` | 三种排序、同分稳定序、分页、跨组织、非法 sort/page、区间上限 |
| `tests/test_episode_detail.py` | 按天序列、`source_distribution`、10 档留存、直接/辅助计数、默认窗口（发布日→今天）、只给 start、`start > end` 的 `invalid_window`、404/422、区间上限 |
| `tests/test_schema.py` | 真实 `PostgreSQL 16` 版本、迁移建表齐全、Alembic 版本号、软删列存在 |
| `tests/test_cycle_sql.py` | SQL `percentile_cont` 中位数/最大值/样本数与纯 Python `cycle_summary` 复算结果一致 |
| `tests/test_logic_offline.py` | 纯函数口径：加权完播率、等长上一区间、`change_pct`、趋势补零、周期统计、排行同分序与分页 |
| `tests/test_auth.py` | 生产默认 fail-closed、裸头/伪造签名/角色提升/过期时间戳/非整数时间戳全部 401、签名跨路径重放 401、naive 按 UTC 与 aware 换算、长度前缀阻断换行拼接、org 换行注入 401、dev 模式裸头放行 |
| `tests/test_endpoints_offline.py` | 不连库的接口级用例：overview/episodes/detail 结构、三种排序、分页、补零、404/401/403/422 |

夹具数据在 `tests/fixtures_data.py`，全部为虚构数据，数字刻意取小以便手算；手算过程见 `docs/checks/expected-values.md`。

## 6. 证据与复跑

```bash
python scripts/export_openapi.py    # 重新生成 docs/openapi.json
python scripts/demo_requests.py     # 重新生成 docs/checks/api-samples.log 中的响应
python scripts/offline_check.py     # 离线口径检查，落 docs/checks/offline.log
python scripts/auth_matrix.py       # 网关信任矩阵 7 条，落 docs/checks/auth-matrix.log
```

`docs/checks/` 下的日志由上述命令与 `pytest` 的真实输出保存而来：

| 文件 | 内容 |
| --- | --- |
| `pytest.log` | 全量用例与退出码 |
| `pg-version.log` | 迁移目标实例的 `SELECT version()` 实测输出 |
| `api-samples.log` | 三个接口与 422/403 反向用例的真实响应 |
| `expected-values.md` | 夹具手算表，与测试断言逐项对应 |
| `offline.log` | 离线检查（12 条纯口径 + 7 条接口级）的真实输出与退出码 |
| `auth-matrix.log` | 裸头、伪造签名、角色提升、过期时间戳、缺 secret、dev 放行、org 换行注入 7 条的实际状态码 |

## 7. 对接点与已知取舍

- 身份：`app/deps.py` 的 `get_principal()` 是 S2-IAM 的桩，替换为平台令牌校验即可；接口只依赖 `Principal(org_id, user_id, role)`。
- 独立听众：源表是日汇总，跨日无法精确去重，因此按「日独立听众之和」定义；若后续有用户级明细，可替换该指标实现而不改接口形状。
- 完播率：采用播放量加权，而非各期或各日简单平均，避免小样本节目拉偏头部指标。
- 时区：`timestamptz` 的日期折算按数据库会话时区（默认 UTC）；业务侧写入与查询应保持同一时区约定。
- 未实现：CSV 导出、定时快照、告警阈值，均不在本单范围。