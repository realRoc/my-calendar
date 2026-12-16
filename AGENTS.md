# my-calendar

一套围绕 **Claude Code / codex 等 AI agent 的本地软件协作工作流**，借苹果日历当"通知总线"落地。核心是三条 AI workflow：

1. **PR 自动 review（pr_watcher）** — 每次 `git push` 触发 `codex` 给该 PR 做跨 org 代码评审，自动发到 PR comment，并往日历写一条带 `codex unarchive <id> && codex resume <id>` 的事件。
2. **一键 AI 修复（MyCalFix.app + `mycalfix://` URL scheme）** — review 给出 ⚠️/❌ 后，从日历事件直接一键起本地 `claude` 修复会话，自动 checkout / 建 worktree / 灌入 fix prompt。
3. **AI 共著标记约定** — 所有"AI 生成、人类未介入"的 PR 评论 / commit 都带可机器识别的共著标记，便于下游 dashboard 区分 AI 与人类活跃度。

这套工作流的方法论来自作者的另一个开源项目 **[git-hired](https://realroc.github.io/git-hired/)**（AI-native 软件协作 / issue-first 上手与 AI review）——my-calendar 是把那套"让 AI agent 深度参与日常软件协作"的思路落到一台本机 + 苹果日历上的实现。

第二条功能线是项目最初的形态：**本地节日提醒系统**。每天扫描未来 7 天的节日（中国法定 + 西方常见 + 自定义），把"提醒事件"写入苹果日历，事件描述里附上你过去在同一节日做过什么、对方反馈如何，方便你做今年的决策。

所有数据都是本地文件——没有数据库、不自建云端。节日提醒功能确实纯本地、不需要任何账号；但上面的 AI workflow（PR review / 一键修复）依赖 GitHub / Codex / Claude 账号，且会把 PR 内容发送给对应服务做评审与修复。

---

## 给 Claude 的工作约定

### 0. 会话开始：检查 MISSING.md（**优先级最高**）

每次新会话开始时，**首先**检查项目根目录是否有 `MISSING.md` 且内容非空。如果有：

1. 主动告诉用户："你有 N 条节日记录待补充：[列出文件中的条目]。要不要现在补一下？"
2. 用户回应后，按 `record-history` skill 流程逐条落盘
3. **关键**：用户说"那天什么都没做 / 不想记"也要写一个最简 history 文件——`action` 填 `未庆祝`，`feedback` 留空。这样下次 daily_check 跑时不会再列出
4. 落盘后无需手动改 MISSING.md，下次 daily_check (每天 06:00) 自动重建
5. 同一会话中，如果你刚为某条写过 history 文件，那条就不要再追问，即使 MISSING.md 还没刷新

如果 MISSING.md 不存在或为空，跳过本步骤，正常处理用户请求。

### 1. skill 触发

当用户说出下面这类话时，**主动调用对应 skill**（不要直接手写文件）：

| 用户说 | 调用 skill |
|---|---|
| "新增/加一个节日"、"X 是个节日，记一下" | `add-holiday` |
| "新增一个家人/朋友档案"、"记一下 X 的偏好" | `add-person` |
| "记一下今天送了 X 给 Y"、"X 说那个礼物 Y/不喜欢"、"补一下反馈" | `record-history` |
| "记一下今天体重 X"、"今天游了泳"、"膝盖/手腕不舒服"、发体态照说"记录一下" | `record-health` |
| "健康周报"、"减脂进展怎么样"、"复盘/调整一下训练计划" | `health-review` |

skill 文件位置：`.claude/skills/<skill-name>/SKILL.md`

---

## 目录结构

```
my-calendar/
├── AGENTS.md                       # 本文件
├── CLAUDE.md                       # symlink → AGENTS.md
├── README.md                       # 用户向：安装/授权/常用操作
├── MISSING.md                      # 待补记录（自动生成；存在即提示 Claude 主动询问）
├── holidays/                       # 节日定义
│   ├── cn-legal/                   # 中国法定节日
│   ├── western/                    # 西方常见节日
│   └── custom/                     # 用户自定义（生日/纪念日等）
├── people/                         # 人物档案
├── history/                        # 过往行为与反馈
│   └── YYYY/                       # 按年分目录
├── health/                         # 个人健康模块（除 README 外全部 gitignore）
│   ├── profile.md                  # 静态档案：身高/生日/伤病/偏好/作息约束
│   ├── medications.md              # 用药登记（active 条目生成每日用药提醒事件）
│   ├── goals/                      # 目标（status: active|paused|done|abandoned）
│   ├── plans/current.md            # 宏观执行计划（health-review 迭代）
│   ├── plans/week.md               # 一周逐日具体建议（health_check.py 数据源）
│   ├── log/YYYY/                   # 每日记录，一天一个文件
│   └── photos/YYYY/                # 体态/餐食照（导入即压缩 ≤1600px JPEG）
├── scripts/
│   ├── holiday_resolver.py         # 解析阴历/可变日期、列出未来 N 天节日
│   ├── calendar_sync.py            # EventKit 写入苹果日历（支持多日历名）
│   ├── daily_check.py              # 节日入口：解析+查历史+写日历（launchd 每天 06:00）
│   ├── health_check.py             # 健康入口：读 week.md/medications/log → 写"健康提醒"日历（launchd 每 30 min）
│   ├── health_state.json           # "健康提醒" 日历事件 ID 索引（gitignore）
│   ├── health_plan_cache.json      # 事件内容 hash 缓存，无变化 tick 不写 EventKit（gitignore）
│   ├── state.json                  # 节日已创建事件 ID 索引
│   ├── pr_watcher.py               # PR 监控入口：扫 open PR → codex review → 写日历（launchd 每 10 min）
│   ├── pr_prompt.md                # codex review 用的 prompt 模板（含 {pr_link} 占位）
│   ├── pr_state.json               # 每个 PR 的 head_sha / thread_id / comment_url / origin_cwd
│   ├── pr_calendar_state.json      # "PR 监控" 日历的事件 ID 索引
│   ├── pr_logs/                    # codex JSONL + 最终回复，每次运行一份
│   ├── launch_fix.sh               # mycalfix:// URL handler：解析参数 → Terminal → claude 修复会话
│   ├── fix_prompt.md               # 修复 prompt 模板（含 {pr_url}/{comment_url}/{branch} 占位）
│   └── install_app.sh              # 编译 + 安装 MyCalFix.app 到 ~/Applications + 注册 URL scheme
├── app/
│   └── MyCalFix/main.applescript   # MyCalFix.app 的 AppleScript 源（自包含；用 path to me 找 bundled launcher）
├── logs/                           # launchd stdout/stderr（launch_fix.log 在 ~/Library/Logs/MyCalFix/）
├── com.YOURNAME.calendar.daily.plist        # 节日任务（install_launchd.sh 渲染）
├── com.YOURNAME.calendar.pr-watcher.plist   # PR 监控任务（同上）
├── com.YOURNAME.calendar.health.plist       # 健康提醒任务（同上）
└── .venv/                          # Python 依赖（pyobjc + lunardate）
```

---

## 文件命名规范

### holidays/

`holidays/<category>/<holiday-id>.md`

- `category`：`cn-legal` / `western` / `custom`
- `holiday-id`：kebab-case 英文 ID（如 `mothers-day`、`spring-festival`、`mom-birthday`）
- 示例：`holidays/western/mothers-day.md`

### people/

`people/<person-id>.md`

- `person-id`：kebab-case，简短可读（如 `mom`、`dad`、`zhang-san`、`li-si`）
- 示例：`people/mom.md`

### history/

`history/<YYYY>/<YYYY-MM-DD>__<holiday-id>__<person-id>.md`

- 双下划线分隔三段
- 日期是事件发生当天（不是录入当天）
- 一个文件 = 一个人 + 一个节日 + 一年
- 示例：`history/2026/2026-05-10__mothers-day__mom.md`

---

## YAML frontmatter Schema

### holiday 文件

```yaml
---
id: mothers-day                    # 必须，与文件名一致
name_cn: 母亲节                    # 必须
name_en: Mother's Day              # 可选
category: western                  # cn-legal | western | custom
date_rule:                         # 必须，三种之一：
  type: fixed                      #   固定公历日期
  month: 12
  day: 25
  # ── 或 ──
  type: lunar                      #   农历日期
  month: 8
  day: 15
  # ── 或 ──
  type: nth_weekday                #   某月第 n 个星期 X
  month: 5
  weekday: 0                       #   0=周一 ... 6=周日（ISO）
  n: 2                             #   第几个；负数表示倒数（-1=最后一个）
default_people: [mom]              # 可选，提醒时会优先关联这些人
lead_days: [7, 1]                  # 可选，提前几天创建提醒事件（默认 [7, 1]）
notes: |                           # 可选，自由备注（送礼参考等）
  妈妈喜欢剧场、古典乐；对玫瑰过敏。
---
```

### person 文件

```yaml
---
id: mom                            # 必须，与文件名一致
name: 妈妈                         # 必须，称呼
relation: mother                   # 可选，关系
birthday:                          # 可选
  type: solar                      # solar | lunar
  year: 1969                       # 可选（出生年，用于算年龄）
  month: 6
  day: 15
preferences: |                     # 可选，喜好
  剧场、古典乐、散文集
allergies: |                       # 可选
  玫瑰、花粉
sizes: |                           # 可选，尺码/型号
  衣服 M、鞋 38
notes: |                           # 可选，自由备注
  ...
---
```

### history 文件

```yaml
---
holiday: mothers-day               # 必须，holiday id
date: 2026-05-10                   # 必须，事件当天 ISO 日期
person: mom                        # 必须，person id
action: 远程订上海大剧院《剧名》门票  # 必须，做了什么
cost: 580                          # 可选，花费（数字，元）
channel: 大麦                      # 可选，购买/送达渠道
feedback:                          # 反馈（可后补）—— 留空字符串表示尚未收到
feedback_recorded_at:              # 反馈录入日期（ISO）
rating:                            # 可选，1-5，5=很满意，1=反响差
                                   #   仅在 feedback 录入时一起填
tags: []                           # 可选，自由打标签（如 ["剧院", "远程"]）
---

正文部分自由发挥：背景、决策过程、对方原话引用、未来注意事项等。
```

**重要**：`feedback` 字段在最初创建时**留空字符串**，表示"已送出但未收到反馈"。后续 `record-history` 在补反馈时会专门搜索这种状态的记录。

---

## 节日 ID / 人物 ID 命名速查

### 已预填的 holiday id

| ID | 中文名 | category |
|---|---|---|
| `new-year` | 元旦 | cn-legal |
| `spring-festival` | 春节 | cn-legal |
| `qingming` | 清明节 | cn-legal |
| `labor-day` | 劳动节 | cn-legal |
| `dragon-boat` | 端午节 | cn-legal |
| `mid-autumn` | 中秋节 | cn-legal |
| `national-day` | 国庆节 | cn-legal |
| `valentines-day` | 情人节 | western |
| `mothers-day` | 母亲节 | western |
| `fathers-day` | 父亲节 | western |
| `qixi` | 七夕 | western (中式情人节) |
| `thanksgiving` | 感恩节 | western |
| `christmas` | 圣诞节 | western |

新加节日时，复用上面的 id 即可；新 id 用 kebab-case。

---

## 脚本入口

```bash
# 看未来 7 天哪些节日命中（不写日历）
.venv/bin/python scripts/daily_check.py --dry-run

# 真跑：扫节日 + 写苹果日历
.venv/bin/python scripts/daily_check.py

# 自定义天数
.venv/bin/python scripts/daily_check.py --days 14

# 查某个节日某人的历史（grep 友好的命名）
ls history/*/*__mothers-day__mom.md
```

---

## 提醒事件长什么样

写入名为 **"节日提醒"** 的专用日历（不污染主日历）。每个节日按 `lead_days` 提前创建全天事件，标题：

> `🎁 母亲节倒计时 7 天 · 5月10日`

事件描述包含：
- 节日 id 与日期
- 关联人物档案要点（偏好/过敏/尺码）
- 历史送礼记录与反馈（按年倒序）
- 建议（基于历史与备注的简单文本）

事件 UID 是确定性的（`my-calendar:<holiday>:<year>:lead<N>`），重复运行不会创建副本。

---

## 调试与排错

- 看 launchd 日志：`tail -f logs/daily.log`
- 强制重建某事件：删 `scripts/state.json` 里对应条目，再跑 daily_check
- 临时禁用某节日：在它的 frontmatter 加 `disabled: true`
- 首次运行会弹"日历访问"权限对话框；如果误点拒绝，去**系统设置 → 隐私与安全性 → 日历**手动勾选 Terminal/Python

---

## Health 模块（个人健康记录 + AI 教练 + 日历提醒）

第四条功能线：把体重/饮食/体态照/运动/伤痛/睡眠/用药落成本地文件当"记忆"，Claude 会话基于这些记忆给建议并按周复盘；`scripts/health_check.py`（launchd 每 30 分钟）把**具体建议**（吃什么、练什么、几点吃药）写成带闹钟的定时事件到独立日历 **"健康提醒"**。schema 与目录约定见 `health/README.md`（唯一入库的文件）。

### 数据分层（五层，各司其职）

| 层 | 文件 | 变更频率 | 谁改 |
|---|---|---|---|
| 档案 | `health/profile.md` + `health/medications.md` | 极低（新伤病/确诊/用药变更/作息变化） | `record-health` |
| 目标 | `health/goals/<goal-id>.md` | 低（只有目标值/期限/status 变了才改） | `health-review` |
| 计划 | `health/plans/current.md`（宏观） | 中（复盘驱动，version 递增，大改先归档 `plans/archive/`） | `health-review` |
| 周计划 | `health/plans/week.md`（逐日具体建议；health_check 数据源） | 高（每周日整体重写；当日 meal2 随第一顿记录动态改） | `health-review` / `record-health` |
| 记录 | `health/log/YYYY/YYYY-MM-DD.md` + `health/photos/YYYY/` | 高（日常随口记，一天一文件 upsert） | `record-health` |

单向依赖：记录 → 复盘 → 计划 → （偶尔）目标。log 是 append-heavy 的事实层，永远不被"改写历史"。

### 日历提醒闭环（health_check.py）

- launchd `com.<user>.calendar.health` 每 30 分钟 tick + RunAtLoad；每次 upsert **今天 + 明天**的事件（提前建事件 + 相对闹钟 → iCloud 同步后 Mac 睡着 iPhone 也会响）
- 每日事件：💊 用药（medications.md 各 active 条目的 `time`，标题不含药名）、🍳 第一顿建议 10:00、🥗 第二顿建议 17:00、🚶/🏊 运动（工作日 09:15 / 周末 15:00，可被 week.md `workout_time` 覆盖）
- **催记录 nag**：12:30 没记第一顿、19:30 没记第二顿、体重 ≥3 天没记 → 建即时提醒事件；record-health 落盘后下一 tick 自动 `remove_event` 清掉
- **当日联动**：用户记第一顿 → record-health 生成第二顿针对性建议 → 改 week.md 当天 `meal2` → 跑 `health_check.py` → 17:00 事件描述更新
- 幂等与降噪：UID `my-calendar:health:<date>:<slot>`；state `scripts/health_state.json`；内容 hash 缓存 `scripts/health_plan_cache.json` 让无变化 tick 零 EventKit 写入；state/cache 30 天滚动清理（日历里的历史事件保留，本身就是记录）
- week.md 缺日期/缺字段 → 内置通用建议兜底，不开天窗
- 饮食建议**只写具体食物 + 手掌法份量，不写热量数字**（用户明确要求）

### 隐私边界（**红线**）

- `health/*` 全部 gitignore（只留 `health/README.md`）——repo 是 public 的，体态照/体重/伤病/用药永不入 git
- 照片导入即压缩（`sips` ≤1600px JPEG）存 `health/photos/YYYY/YYYY-MM-DD__<slug>.jpg`，原图不复制进 repo
- 用药日历事件标题只写"💊 用药提醒"，药名只出现在事件描述里（锁屏通知不暴露）
- 任何会被 commit 的文件（AGENTS.md、skill、脚本、测试）里不得出现具体健康数值或照片

### 趋势查询（无数据库）

```bash
grep -H "weight_kg:" health/log/*/*.md   # 文件名排序即时间序
ls health/log/2026/ | tail -14           # 最近两周的记录
```

### 调试

- `tail -f logs/health.log` 看每次 tick
- `.venv/bin/python scripts/health_check.py --dry-run` 看本 tick 会写什么
- 强制重建某事件：删 `scripts/health_state.json` + `health_plan_cache.json` 里对应 key 再跑一次
- 单测：`scripts/test_health_check.py`（纯逻辑：week.md 解析、事件构建、nag 判定、hash 缓存、state 清理）

### 未来扩展（设计好但暂未实现）

- 多目标并行（增肌期/恢复期）：goals/ 下多个 active 文件，plan frontmatter 的 `goal:` 指向主目标
- MISSING.md 复用：长期漏记（如连续 7 天无 log）升级到会话开始提醒通道

---

## 模块化架构约定（新增模块时照此办理）

my-calendar = 多个互相独立的模块（节日 / PR 监控 / health / 未来更多），共享同一套基础设施。新模块按下面五件套接入，**不要**发明新模式：

1. **数据**：根目录一个模块目录，markdown + YAML frontmatter，kebab-case id，按 `YYYY/` 分年；schema 写在该目录的 `README.md`
2. **隐私**：个人数据 gitignore（`<module>/*` + `!<module>/README.md`），schema 文档入库
3. **交互**：读写走 `.claude/skills/<skill>/SKILL.md`（AGENTS.md 触发表加一行），不直接手写文件
4. **自动化**（可选）：`scripts/<module>_check.py` 挂 launchd，写**独立日历**（复用 `calendar_sync.upsert_events(calendar_name=...)`），确定性 UID `my-calendar:<module>:...`，state 存独立的 `scripts/<module>_state.json`
5. **主动提醒**（可选）：待办类信息写进 MISSING.md 复用"会话开始检查"通道

隔离原则：模块间不共享 state 文件、不共享日历、gitignore 各自独立成块；共享的只有 `calendar_sync.py` / `log_setup.py` 这类基础设施和文件命名/frontmatter 风格。

---

## PR 监控（pr_watcher）

第二条独立功能：自动 review 自己跨 org 提交的 PR；`pr_watcher_extra_search_queries` 里配的搜索也会被 launchd 兜底扫到（比如某个仓库里别人提到 main 的 PR），别人的 PR 照样评审、发评论、写日历，但不生成修复入口，由作者自己修。

### 触发模型（两个即时通道 + 一个保守兜底）

**主通道 — 全局 git pre-push hook（即时）**

- `git config --global core.hooksPath ~/.config/my-calendar/git-hooks`
- 每次本地 `git push` 到 GitHub remote 时，hook 异步 fork 一个后台进程
- 后台进程 8 次 × 7.5s ≈ 60s 内轮询 `gh pr list --head <branch>` 找 PR
- 找到 PR + 验证 `base == default` → `pr_watcher.py --force <pr-url>`
- hook 本身立刻返回 0，不阻塞 push

**本地 PR 创建后 hook（即时）**

- `~/.config/my-calendar/git-hooks/pr-created <pr-url> [origin-cwd]`
- 给 `gh pr create` / gstack `/ship` 这类本地 PR 创建工具调用
- 验证 `base == default`，按 `(pr_url, head_sha)` 做短窗口去重，再异步触发 `pr_watcher.py --force <pr-url>`
- 解决 `/ship` 先 push、后创建 PR，PR 创建晚于 pre-push 轮询窗口导致漏 review 的场景
- 如果任一即时触发链路从 Codex Desktop 发起，`pr_review_trigger.sh` 会先用 `open -g -a Terminal <tmp.command>` 把真正的 `pr_watcher.py --force` 交给 Terminal 跑；这样 EventKit 写入归属到已授权的 Terminal，而不是没有 Calendar 权限的 Codex app。可用 `MY_CALENDAR_PR_TERMINAL_BRIDGE=0` 禁用，或设为 `1` 强制走桥接。

**轻量 `/pr` 通道 — 当前 session 编排 Opus review（默认）**

- `.agents/skills/pr/scripts/light_pr.sh` 创建/更新 PR 时默认不再触发后台 `pr_watcher.py --force`
- helper 只在本次 `git push` 上设置 `MY_CALENDAR_PR_SKIP_PRE_PUSH_REVIEW=1`，让全局 pre-push hook 保留 repo-local `pre-push.local` 安全检查，但跳过 detached review 触发
- PR 创建/更新后，helper 调 `scripts/pr_session_review.py --claim` 把当前 head SHA 标为 `pending_review_source=current-session`，避免 launchd 兜底在当前 Codex/Claude session review 期间抢跑
- 当前 session 调 `.agents/skills/pr/scripts/review_with_opus.sh`，用 `claude-opus-5-5`（Claude 订阅优先，失败才走 Teamorouter API），**默认 `--effort xhigh`**（可用 `REVIEW_EFFORT` 覆盖为 low/medium/high/xhigh/max，非法值直接报错退出）；退到 Teamorouter API 时用 `REVIEW_API_EFFORT`（默认 `high`），因为 API 上同样的活慢得多：teamo-tag#1089（118 行）xhigh 在 API 上 1202s、high 887s，订阅上 xhigh 108s；大 PR 退到 API 仍可能超时，主路径是订阅。**评审能读仓库（12-16 起）**：脚本把被评审的 head commit 浅拉到临时目录（符号链接按普通文件检出，防止 PR 塞一个指向 `~/.ssh` 的链接），评审在里面用只读工具 `Read` / `Grep` / `Glob` 读调用方、存储、配置、`AGENTS.md` / `CLAUDE.md` 等仓库规则；`--permission-mode dontAsk` 下工作目录以外的路径一律被拒，没有 Bash，PR 的代码不会在本机运行。拉不到仓库时退回只看 diff，评论里会写明「只看了 diff」。**diff 太大时（12-16 起）**：提示词经 stdin 交给 `claude`，CLI 拒收超过 10 MB 的输入（dsh-screensaver#29 的生成单文件 `themes/*/index.html` 让 diff 到了 12 MB，6 次尝试全失败）。现在 diff 总量超过 `REVIEW_DIFF_MAX_BYTES`（默认 800000）时，`diff_budget.py` 先把单个文件 diff 超过 `REVIEW_FILE_DIFF_MAX_BYTES`（默认 200000）的文件留在 diff 外，还超就从最大的文件开始拿掉；没超的 PR 照旧整段发送。被拿掉的文件仍在评审范围内、检出目录里可以按需读，提示词和评论都会列出文件名和大小。评审看六个方面：正确性与安全、系统复杂度、性能影响、与仓库现有内容冲突、代码注释、PR 说明，每条评论都带一张表，逐项写查了什么、结论是什么，通过时也不再只有一句「未发现问题」。严重度：P0（严重生产影响）和 P1（合并前该修：可触发的 bug、真实路径上的性能退化、和仓库规则或已有机制冲突、明显过度的复杂度、PR 说明或注释写错了行为）都判 `❌ 暂不可合并`；P2（注释缺失、PR 说明不清等）只作建议、不挡合并。有仓库时 P0/P1 必须写出读到的 `文件:行` 作证据，确认不了的最多算 P2。结构化 JSON-Schema 输出由 `render_review.py` 确定性渲染并本地推导结论；引用没改动的文件时会核对文件确实在检出目录里、行号不越界，否则重试。非法响应最多重试 3 次，每次有 `REVIEW_TIMEOUT_SEC`（默认 1500s）的上限，watcher 侧给两次、总共 55 分钟（`OPUS_FALLBACK_TIMEOUT_SEC`）。**为什么改**：12-16 前是 `low`、无工具、只有 P0 挡合并，teamo-tag 527 次评审只拦了 2 次，#1054 照样放行、上线后全站 `database is locked`。实测（opus-5-5、订阅、有仓库）：#1054（约 1000 行）xhigh 约 330s，抓到调模型时占着写锁和两处漏提醒；high 约 100–140s、漏过一次写锁；#1088（约 1300 行）high 约 160s
- 评论由 `scripts/review_and_post.sh` 发布：它复验 PR SHA（claim 前 / claim 后 / 发布后各一次；发布后才发现 head 移动时**保留**刚发的评论——它带 SHA 标记和可见"评审 commit"行，是对那个 commit 的有效评审——只是不记录、退出非 0，新 head 由 push 触发自己的评审。不再 DELETE：发了又删会让 SHA 没有评审）、按**当前登录账号 + canonical AI marker + head SHA** 复用已存在的同 SHA 评论避免重复、校验发出内容，再调 `scripts/pr_record_review_trigger.sh <pr-url> <comment-url> <origin-cwd>` 写 "PR 监控" 日历。如果调用方是 Codex Desktop，后者会用 Terminal bridge 执行 `scripts/pr_session_review.py --record`。**注意**：复用判定**必须**带作者校验（`gh api user --jq .login`）——marker 只是评论正文里的纯文本，任何能评论该 PR 的账号都能照抄 `pr-watcher-head-sha` 和 model marker，只按 marker 匹配就会把攻击者控制的正文当成本次 review 写进日历。同时**不要**把 `pr-review-model` marker 纳入复用判定：codex watcher 发的 canonical 评论没有这个 marker，要求它会漏掉它，导致同一 SHA 重复发评论、然后在 record 阶段被拒
- reviewer 子进程的凭据由 `review_with_opus.sh` 显式从 `~/.claude/settings.json` 解析并 export。宿主（如 Claude Desktop，`CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST=1`）可能只注入自己的 `ANTHROPIC_BASE_URL` 而不下发 token，此时若照搬环境变量，config 检查会直接失败、或子进程报 `Not logged in`
- 老的异步路径仍保留：`light_pr.sh --trigger-async-review` / `--trigger-only`、普通 `git push`、外部工具调用 `pr-created`、launchd 兜底都继续走 Codex 驱动的 `pr_watcher.py`，不使用 Opus

**兜底通道 — launchd 10 min 轮询**

- `com.<user>.calendar.pr-watcher`，`StartInterval=600`
- 安装时间之前已存在且没有 post-install 活动信号的未知 PR 只 seed，不做历史补评；安装时间之后创建、更新或出现新 head commit、但即时 hook 漏掉的 PR，兜底首次见到也会 review
- 抓保守漏网场景：post-install first-seen PR、历史 PR 的 post-install 活动 / head commit、后续 missed commit、pending review 恢复、push 时网络抖动导致 hook 失败后的下一次 SHA 变化等
- 休眠不唤醒 Mac
- 每次 tick 单次最长 25 分钟，超时杀掉 codex

### 已知不被 hook 抓到的场景

| 触发源 | hook 抓到？ | launchd 兜底？ |
|---|---|---|
| 本机 `git push` | ✅ 立即 | — |
| 本机 `gh pr create` / `/ship` | ✅ 调用 `pr-created` 时立即 | ✅ ≤10min |
| GitHub 网页 UI 创建/编辑 PR | ❌ | 安装后新 PR 首次 ≤10min；后续 commit/retry ≤10min |
| 其他机器 push | ❌ | 安装后新 PR 首次 ≤10min；后续 commit/retry ≤10min |
| PR bot 自动 commit | ❌ | 安装后新 PR 首次 ≤10min；后续 commit/retry ≤10min |

### 单次 tick 流程

1. `gh api graphql` 一次拉所有 open PR（跨 org，author=@me）
2. 过滤：`baseRefName == repository.defaultBranchRef.name`
3. 与 `scripts/pr_state.json` 比对：
   - 首次见到且 PR 创建时间 / 最新 head commit 时间 / PR updatedAt 都早于 watcher `installed_at` → seed 落 head_sha，**不做历史补评**
   - 首次见到且 PR 创建时间 / 最新 head commit 时间 / PR updatedAt 晚于 watcher `installed_at` → 标记 pending 并触发 codex
   - head_sha 未变 → 跳过
   - head_sha 变了 → 触发 codex
   - 失效的 `pending_review_sha` → 先查 GitHub 是否已有本 watcher 的 AI 评论；查到则推进 state 防重复，确认没有才清 pending 并重试，查询失败则保留 pending 等下轮。**watcher 自己的 pending（source=`poll` / `poll-first-seen` / `force` / `*-head-moved`）只在持 per-PR flock 的进程活着时有效**：谁拿到了 flock 就说明 owner 已退出，立即按失效处理，不等 35 分钟；只有 `/pr` 的 `current-session` claim（claim 后会放开 flock）才走 `PENDING_REVIEW_STALE_SEC` 计时
   - 上一次评审失败（`review_failed_sha == head`）→ 即使 baseline 没变也重试；同一 SHA 失败满 `MAX_REVIEW_ATTEMPTS_PER_SHA`（3）次后 tick 不再重试、通知人工，`--force` 仍可重试
4. codex 调用：`codex exec --json --dangerously-bypass-approvals-and-sandbox -s danger-full-access --skip-git-repo-check -C /tmp/codex-pr-runs/<uuid> "<prompt>"`，用 `start_new_session=True` 起独立进程组以便 cancel 时能 `killpg` 整片
5. 从 JSONL 第一行抓 `thread_id`（用于 `codex resume`）；跑完后 `codex archive <thread_id>`，不让评审线程堆在 Codex App 任务列表里（2026-11-24 曾堆到约 1.8k 条）
6. codex 退出后先重新 `gh pr view` 校验当前 `headRefOid`；进入 persist 锁临界区、真正写日历 / `.meta` / state 之前再复验一次；本地 artifact 写完后还会最后复验一次。如果 head 已经变了，即使没收到 cancel marker，也丢弃或回滚旧 run 的日历 / `.meta` / state 写入，标记最新 SHA 为 pending，并在同一 per-PR 串行上下文里重启 review。
7. **codex 只起草、不发评论**：`pr_prompt.md` 要求 codex 把评论正文作为最终回复（`-o last.txt`），禁止 `gh pr comment` / 删除 / 编辑评论。由 watcher 统一发布（`publish_review_comment`）：先按"当前登录账号 + AI marker + 当前 head SHA marker"查 GitHub，已有就复用（同 SHA 只一条）；查询失败就不发（无法证明没有重复）；否则 `gh pr comment --body-file` 发一条，正文前由 `render_review_comment` 加 AI 共著标记 + head SHA 标记 + 可见的"评审 commit：`<sha8>`"行。**永不删除 / 编辑已发评论**——旧 SHA 的评论留着，靠 SHA 标记和可见行说明它只针对那个 commit（askmanyai#613 11-13 15:42：codex 先发了格式坏的评论、自己 DELETE、再撞 capacity 失败，该 SHA 最终没有评审）。
   - **同轮兜底**：codex 没给出可用草稿（非 0 退出、`turn.failed` 如 "Selected model is at capacity"、超时、正文缺结论行）→ 同一次运行里改用 `/pr` 的 Opus 评审 `~/.claude/skills/pr/scripts/review_with_opus.sh`（在 scratch 里 `git init` 的临时仓库跑，不依赖 origin_cwd；脚本必须声明 `REVIEW_PROVIDER="claude-subscription"` 且输出同值，否则拒用——**只走 Claude 订阅，不用 Teamorouter key**）。兜底期间新 commit 的 cancel marker 同样会杀掉它；兜底结束后再复验 head。评论带 `<!-- pr-review-model: claude-opus-5-5; provider: claude-subscription -->`。
   - **失败立即释放**：codex 和 Opus 都没出评审（或发布 / dedup 查询失败）→ 立刻清掉本次 `pending_review_sha`、记 `review_failed_*`、发"⚠️ PR review 失败，稍后自动重试"通知；下一轮 tick / `/pr` 可以马上接手。
8. EventKit 写到独立日历 **"PR 监控"**，UID = `my-calendar:pr-comment:<pr_url>:<sha>`
9. watcher 只评审、不修复：结论 ❌ / ⚠️ 由写这个 PR 的原会话自己修（见下节）

### 评审不过谁来修：原会话（2026-11-24 起）

- 修复在写这个 PR 的会话里做：`/pr` 第 4 步 `wait_for_review.sh` 等到评论，按 `REVIEW_RESULT` 走——`pass` 停，这个 PR 不再改代码、不再推送，P2「建议」也不改（每推一次都要对新 head 重新评审，改一个不挡合并的 P2 就多一整轮开发和评审，teamo-tag#1098 因此多跑了两轮），只在报告里列出来让人定，PR 正文可以用 `gh pr edit` 改（不产生提交、不触发评审）；`fix` 先核对远端头部和本地 `HEAD` 都是被评审的 SHA（远端已变就回去等；本地落后就快进；超前或分叉就停），再在原会话里修 Blocker / P0（Claude 评审的「合并前要改」：P0 和 P1；P2「建议」反正这轮要推，只顺带改几行就完、不用加测试的，比如补注释、改 PR 正文；要加参数、分支、异常处理或测试的不改，列进报告）、跑自检、普通 `git push`，pre-push hook 触发下一轮评审，再等；连续 5 轮不过、推送被别人抢先且 `--ff-only` 合不上、要做设计决定、或连续两次等超时，就停下交给人。
- watcher **不再**自己起修复会话。原先的自动修复循环（`maybe_start_auto_fix` → `MYCALFIX_MODE=yolo launch_fix.sh`）已删：它在 Terminal 新开一个 claude 会话，从当时的远端头部建临时 worktree，和还在等评审的原会话同时修同一组 blocker。原会话先推，临时会话就基于旧提交、推送被拒，停在没人看的窗口里问人（11-24 晚 teamo-tag#772、teamo-router#1425、askmanyai#652 各开了 1–3 个，一个都没进 PR）。
- 没人在等的 PR（原会话已关、launchd 首评）：照旧只写日历事件 + 通知，事件描述里的 MyCalFix 链接由人点了再修。
- 配置里的 `auto_fix` 和 `--reset-auto-fix` 一并删除；旧 config 里残留的 `auto_fix` 键会被忽略。

### 进行中收到新 commit：cancel + restart（issue #26）

同一 PR 在 codex review 进行中又收到新 commit（典型场景：本机连续 `git push`），不再排队，而是 **立即把进行中的 review 取消，并基于最新 sha 重新开始**：

1. 新的 `pr_watcher --force <url>` 抢 per-PR flock 失败（旧 leader 还在跑）
2. 立刻写 `locks/<safe_id>.cancel` marker，并发右上角通知 **🛑 PR review 已取消**
3. 旧 leader 的后台 watcher 线程每 500ms 轮询 marker，发现就 `killpg` 掉 codex 整个进程组（codex + 子 gh / git / node helpers）
4. 旧 leader 的 `process_pr` 走 cancel 短路：**不写日历事件、不写 `.meta.json` sidecar、不更新 `pr_state.json[<pr_url>].last_commented_sha`**，只保留 `.jsonl`（末尾追加 `_killed_by_watcher reason=cancelled_new_commit`）方便事后排查
5. 旧 leader 释放 flock；新 --force 拿到锁，发右上角通知 **🔁 PR review 重启** ，对最新的 head_sha 重新跑一次完整 review

**Persist 锁的原子边界（PR #27 high finding 修复）**：codex 退出后、`process_pr` 写日历 / `.meta` / state 之前还有一段窗口。早先的"在 upsert_events 之前 synchronously 再 check 一次 marker"是 check-then-act：marker writer 可以在 check 通过 *之后* 但 `upsert_events` *之前/之中* 出现，旧 review 还是会落盘。
现在做法：每个 PR 多一把 `locks/<safe_id>.persist.lock`，
- `signal_cancel_and_wait_for_lock` 在 `touch()` cancel marker 时持这把锁；
- `process_pr` 在"最终 check marker + 写前复验当前 head + `upsert_events` + 写 `.meta` + 推进内存 state + 写后复验当前 head"这一段持同一把锁；写后复验发现 head 已移动时，会删除刚写的旧日历事件、删 `.meta`、恢复 state，然后重启最新 SHA。若 EventKit 删除旧事件失败，`pr_state.json` 会保留 `pending_calendar_delete_keys`，下次处理同一 PR 前先重试清理。
两者互斥，于是 marker write 与 leader 的不可逆写入完全 totally ordered：要么 marker 在 leader 进入临界区之前落地（leader 看到 marker，短路，不写日历），要么 head 在写前或写后复验时已经移动（leader 丢弃 / 回滚旧 review 并重启，失败的日历删除也保留 retry 指针），要么 marker 在 leader 释放 persist 锁之后才落地（leader 这次 review 完整落盘，下一轮 --force 用新 marker 再触发一次 fresh review）。marker 不再可能"夹在 check 和 write 中间"，head 也不能在评论查找后、持久化期间悄悄变更却让旧 review 留在日历 / `.meta` / state 且没有后续清理路径。

要点：
- 同一 PR 串行（cancel + restart 保持这个语义）；不同 PR 之间继续并行
- N 次快速 push 不会堆 N 个 review；最终只会留下 1 个 review，对应最后一个 sha
- launchd 兜底 tick 路径遇到 in-flight review 时仍然 **skip**，不参与 cancel（设计取舍：兜底每 10 分钟跑一次，没必要打断当前 review；下一轮自然 re-check）
- crash 后如果恢复到已存在的 GitHub AI 评论，优先保证同一 SHA 不再重复评论；这条恢复路径只推进 state / 缓存 comment body，不重建日历事件或 `.meta.json` sidecar
- 通知用同一 `group="pr-watcher:<pr_url>"`，terminal-notifier 会把同组旧 banner 替换成最新一条，多次 cancel/restart 不会刷屏
- **不要**再加"写 cancel marker"的新代码路径而绕过 `signal_cancel_and_wait_for_lock`：persist 锁约定要求 marker writer 必须在 persist 锁里 `touch()`，绕过会让 PR #27 修复失效

### 关键文件

| 路径 | 作用 |
|---|---|
| `scripts/pr_watcher.py` | 入口 |
| `scripts/pr_prompt.md` | codex prompt 模板（含 `{pr_link}` 占位） |
| `scripts/pr_session_review.py` | 当前 session `/pr` 路径：claim 当前 SHA、record 已发布的 review 评论到日历/state |
| `scripts/pr_record_review_trigger.sh` | 当前 session review 的 Terminal bridge；Codex Desktop 无 Calendar 权限时由 Terminal 执行短写入 |
| `scripts/pr_local_trigger.sh` | hook 后台 worker：轮询找 PR → 调 pr_watcher --force |
| `scripts/pr_created_trigger.sh` | PR 创建后入口：抽取 PR URL → 调 shared review trigger |
| `scripts/pr_review_trigger.sh` | shared review trigger：base/default 校验 + same-PR/SHA 去重 + 异步 `pr_watcher --force` |
| `scripts/install_git_hook.sh` | 一次性安装：设 global core.hooksPath |
| `scripts/install_launchd.sh` | 安装两个 LaunchAgent（daily + pr-watcher 兜底） |
| `~/.config/my-calendar/git-hooks/pre-push` | 全局 hook 本体（不在 repo 里，由 install_git_hook.sh 写入） |
| `~/.config/my-calendar/git-hooks/pr-created` | 本地 PR 创建工具调用的全局 hook（由 install_git_hook.sh 写入） |
| `~/.config/my-calendar/git-hooks/logs/trigger.log` | 每次 push 触发的轨迹日志 |
| `scripts/pr_state.json` | 每个 PR 的 last_commented_sha / thread_id / comment_url |
| `scripts/pr_calendar_state.json` | "PR 监控" 日历的 event_id 索引（与节日 state.json 隔离） |
| `scripts/pr_logs/<ts>__<owner>_<repo>_<n>.jsonl` | codex 每次完整 JSONL 输出 |
| `scripts/pr_logs/<ts>__<owner>_<repo>_<n>.last.txt` | codex 最终消息（写日历正文用） |
| `logs/pr-watcher.log` / `.err` | launchd 标准输出/错误 |

### 手动入口

```bash
# 一次性安装（已装过则幂等）
bash scripts/install_git_hook.sh         # 全局 pre-push hook
bash scripts/install_launchd.sh          # 节日 daily + PR 兜底 launchd

# 看候选 PR（不调 codex、不写日历）
.venv/bin/python scripts/pr_watcher.py --dry-run

# 首轮 seed：把现有 open PR 的 head_sha 全部记下，永远不评论
.venv/bin/python scripts/pr_watcher.py --seed-only

# 真跑：扫 → 触发 codex → 写日历
.venv/bin/python scripts/pr_watcher.py

# 对指定 PR 强制跑一次（绕过 state 检查；base 校验在 trigger 脚本里做了）
.venv/bin/python scripts/pr_watcher.py --force https://github.com/<owner>/<repo>/pull/<n>

# 忽略夜间节流，立即执行
.venv/bin/python scripts/pr_watcher.py --ignore-throttle
```

### per-repo opt-out

某个 repo 不想被 hook 触发：

```bash
git -C <repo-path> config core.hooksPath .git/hooks
```

某个 repo 已有自己的 pre-push（CI 校验等）想保留：把它改名为 `.git/hooks/pre-push.local`，全局 hook 会自动 exec 它，失败也会让 push 失败（保持原语义）。

### 配置

`~/.config/my-calendar/config.json` 可选，目前支持：

| key | 默认 | 说明 |
|---|---|---|
| `codex_concurrency_cap` | `10` | 全机器同时跑 codex 的最大数量。pr_watcher 用 `locks/codex-slot-{1..N}.lock` 实现 N 个 slot 的信号量；想给小机器/紧预算降并发就把这个数调小（如 `4`）。**调大也不会被拦**，但 codex 同时执行数、CPU/网络和 LLM 调用成本会随之线性上升——自行评估机器和预算能承受。**严格 JSON integer** 校验：`2.5` / `"4"` / `true` / 负数 / 0 都会落回默认 10 + 一行 stderr 警告，不会崩 |
| `pr_watcher_extra_search_queries` | `[]` | 额外的 GitHub 搜索条件（字符串数组），launchd 兜底每轮除了自己的 PR（`author:@me`）还扫这些，按 PR 链接去重；仍然只审 base 是默认分支的。例：`["is:pr repo:teamo-lab/teamo-tag base:main state:open archived:false -author:@me -author:app/teamo-tag-floatdevops"]`。作者不是 gh 当前登录账号的 PR，日历事件里不放 MyCalFix 链接和 paste-ready 命令。某条搜索失败只记一行日志、跳过，不影响自己的 PR。不是字符串数组会被忽略并 warning |
| `review_fallback` | `{"enabled": true, "opus_script": "~/.claude/skills/pr/scripts/review_with_opus.sh"}` | codex 没出评审时同轮改用 Opus（Claude 订阅）。脚本不是订阅版（没有 `REVIEW_PROVIDER="claude-subscription"`）会被拒用并记失败 |
| `codex_exec` | `"inherit"` | PR 自动 review 调 `codex exec` 时默认不传 `-m` / `-c` 模型参数，直接继承 Codex CLI 的 `$CODEX_HOME/config.toml`（也就是手动 `codex exec` 的默认模型/推理/速度配置）。如果 Codex Desktop 当前选择尚未同步到 CLI config，可在这里显式镜像：`{"model":"gpt-5.6-sol","model_reasoning_effort":"medium","service_tier":"priority"}`。除 `model` 会转成 `-m` 外，其他 scalar key 会按 `-c key=value` 透传给 Codex CLI；复杂对象会被忽略并 warning |

> ⚠️ 已移除：`mycalfix_interactive_claude`。MyCalFix 现在用 osascript 对话框 per-click 选 mode，不再读 config 文件。写在 config.json 里也会被忽略。想跳过对话框（脚本化用途 / sticky preference）请 `export MYCALFIX_MODE=yolo|interactive|cancel` 给 launcher 进程。

示例 `config.json`：

```json
{
  "codex_concurrency_cap": 4,
  "codex_exec": {
    "model": "gpt-5.6-sol",
    "model_reasoning_effort": "medium",
    "service_tier": "priority"
  }
}
```

### 调试

- `tail -f logs/pr-watcher.log` 实时看 launchd 兜底
- `tail -f ~/.config/my-calendar/git-hooks/logs/trigger.log` 看每次 push 的触发链路
- 验证 hook 装好：`git config --global --get core.hooksPath` 应该返回 `~/.config/my-calendar/git-hooks`
- 某个 PR 想要 re-review：直接用 `--force`；如果删 `pr_state.json` 里那条记录，安装后创建/更新或有新 head commit 的 PR 下次 tick 会当 first-seen 重新 review，静态历史 PR 会重新 seed
- codex 单次卡死：进程会被 25min 超时杀掉，state 不会更新，下轮会重试
- 想 resume 某次 codex session：日历事件描述里有 `codex unarchive <thread_id> && codex resume <thread_id>` 命令，直接复制执行（评审线程跑完即归档，`codex resume` 不接受已归档的会话，所以要先 unarchive）
- 模拟 push 测试 hook：`echo "refs/heads/<branch> sha refs/heads/<branch> sha" | bash ~/.config/my-calendar/git-hooks/pre-push origin <remote-url>`

### 设计取舍

- 用 `(pr_url, head_sha)` 作为幂等键。force-push 改了 SHA 才会重新触发评论——这就是"同一 commit 只评论一次"的语义
- 日历事件用独立日历 "PR 监控"，避免和节日提醒混在一起
- 不过滤 draft PR（用户当前选择）。如果以后想跳过 draft，在 `fetch_open_prs` 后加 `if pr.is_draft: continue`
- 不主动跑静态历史 PR：安装时间之前已存在且没有 post-install 活动信号的 open PR 只 seed，不评论；安装后的新建 / 更新 PR 或新 head commit 即使即时 hook 漏掉，兜底也会首次 review。这里把 `updatedAt` 当保守兜底信号，可能让安装后被评论/编辑过的历史 PR 多 review 一次，但避免旧 commit 在安装后才 push 时漏审。
- codex 用 `-s danger-full-access` + `--dangerously-bypass-approvals-and-sandbox`，cwd 隔离在 `/tmp/codex-pr-runs/<uuid>` 但 sandbox 实际是 full access。prompt 模板里明确写了"只读 diff、只发评论、不改文件、不 push"——如果 PR 描述/diff 里有 prompt injection 试图让 codex 干别的，理论上 codex 可能被诱导。这是 yolo 模式的固有 trade-off

---

## AI 共著标记约定（issue #18）

本仓库所有"AI 自动生成、人类未介入"的产物在 GitHub 上**必须**带可机器识别的共著标记。GitHub 没有 first-class 的"共著评论"概念（commit 里有 `Co-Authored-By:` trailer，但评论里没有），所以靠**约定的 footer / 头部标记**+ prompt 模板硬约束实现。

### 三个落点

| 产物 | 标记位置 | 规范文本 |
|---|---|---|
| pr_watcher / `/pr` 发的 PR review 评论（codex 或 Opus 起草） | 评论 body **开头** | <pre>> 🤖 由 `&lt;评审模型&gt;` 自动评审<br>&lt;!-- ai-coauthor: codex; agent: pr_watcher; mode: automated --&gt;<br>&lt;!-- pr-watcher-head-sha: &lt;head_sha&gt; --&gt;</pre>（Opus 起草的再加一行 `pr-review-model` 注释；随后是可见的 `**评审 commit**：\`<sha8>\`` 行） |
| claude 通过 MyCalFix 起的修复 commit | commit message body | `Co-Authored-By: Claude <noreply@anthropic.com>`（Claude Code 默认自动加，fix_prompt.md 强制保留） |
| 手敲的、纯人类 PR / 评论 | 无标记 | — |

### 为什么 codex 评论用 blockquote + HTML 注释两层

- **blockquote**（可见）让 GitHub 上看到评论的人立刻知道这条不是手敲的——避免外人误以为我亲自写了 30 个文件的 review
- **HTML 注释**（GitHub 渲染时不显示）给未来的扫描器一个**稳定的 grep key**：`<!-- ai-coauthor: ...`。下游 dashboard（issue #17）可以靠这一行做精确 bucket，不用解析中文 emoji 文本；`pr-watcher-head-sha` 则用于 watcher 确认评论覆盖的是当前 commit，避免秒级时间戳复用旧评论。
- 两个都丢掉的话，统计就会把 AI 评论错算成人类活跃度

### 为什么 MyCalFix 修复 commit 用 `Co-Authored-By:`

- GitHub 原生识别这个 trailer：commit 页面会显示两个头像
- Claude Code 默认会自动加；fix_prompt.md 第四步显式要求保留，防 hook / 编辑器吃掉
- 与 pr_prompt.md 的 blockquote 标记互为镜像——一个标记 PR 评论，一个标记 PR commits，#17 dashboard 可以从两个数据源交叉验证

### prompt 模板的硬约束

- 评论标记不再靠 prompt：codex 只起草正文，`pr_watcher.render_review_comment` 在发布时统一加 AI 标记 + 当前 head SHA 隐藏标记 + 可见"评审 commit"行；`review_and_post.sh` 加同样的头。`scripts/pr_prompt.md` 第 4–5 步要求 codex 不发 / 不删 / 不改评论、不自带标记、最终回复就是以结论行结尾的正文
- `scripts/fix_prompt.md` 第 4 步要求 commit message body 同时包含 `Reviewed-Comment:` 和 `Co-Authored-By: Claude` 两条 trailer，并解释这是与 pr_prompt.md 镜像的同一套约定

### 测试守门

`scripts/test_pr_watcher.py::AICoAuthorMarkerContractTests` 锁住发布出去的评论头（`render_review_comment` 输出的 blockquote、HTML metadata、head SHA metadata 依次在正文之前、可见"评审 commit"行）、pr_prompt.md 的"不发 / 不删评论、最终回复即正文"约束，以及 fix_prompt.md 的 `Co-Authored-By:` trailer。任何改动把这些字符串拼错或挪位置，测试都会红。

### 老评论怎么办

不动。向前生效。历史评论保持原样，#17 dashboard 的人类活跃度统计应该从启用日（PR #23 land 起）开始算才干净。

---

## PR review 修复入口（MyCalFix.app + mycalfix:// URL scheme）

第三条独立功能：codex 写了 review 之后，从日历事件直接一键起本地 `claude` 修复会话，不用手 cd / checkout / 拷链接。

### 触发链路

```
PR 监控日历事件（verdict 是 ⚠️ 或 ❌）
  ├─ 描述里贴 MyCalFix 链接：mycalfix://fix?repo=...&branch=...&comment=...&pr=...&origin_cwd=...
  ├─ 描述里贴 Mac 终端命令：open 'mycalfix://...'
  └─ 描述里同步贴一段 paste-ready bash 命令（无 .app 时降级）
       ↓ 在 macOS 上点链接或复制 open 命令
  MyCalFix.app（on open location）
       ↓ 调
  scripts/launch_fix.sh '<url>'
       ↓
  - python urllib.parse 解析 URL，校验 scheme=mycalfix / action=fix
  - 交叉校验 pr URL ∈ 同一 owner/repo（防止 repo=safe/x + pr=evil/y）
  - launcher（.app 进程）**不**对 origin_cwd 做任何 git 校验：跑在 .app TCC
    沙箱里，`git -C ~/Desktop/<repo>` 大概率 EPERM，校验会把所有路径打去 picker
    - URL 给了 origin_cwd → 透传给 Terminal-side 脚本
    - URL 没给 → osascript 文件夹选择器（picker），用户取消则 abort
  - **真正的 origin 校验**移到 Terminal-side `.command` 脚本里（Terminal.app 有自己
    的 TCC 权限，不受 .app 沙箱限制）：跑 `git -C <origin_cwd> remote get-url origin`，
    归一化（剥 `.git` + 尾部斜杠 + `^.*github\.com[:/]` 前缀）后跟 URL 的 `repo`
    比对，不一致就 `mycalfix_abort`，**在 fetch / worktree-add 之前**就停下来，
    避免修复跑到错误仓库甚至 push 到错误远端
  - `.command` 用 `set -euo pipefail` + 给 `git fetch` / `git worktree add` / `cd`
    显式 `|| mycalfix_abort`，任一步失败立刻停,不会 fall through 到 `claude`
  - 渲染 scripts/fix_prompt.md → 替换 {pr_url}/{comment_url}/{branch}/{worktree_dir}/{origin_cwd}/{local_branch}
  - 把 Terminal 命令写到 `/tmp/mycalfix.XXXXXX.command`，用 `open -a Terminal <file>` 打开
    （**不**用 `osascript do script Terminal`：那走 AppleEvents/Automation TCC，未签名 .app
    经常被静默拒绝 -1743 errAEEventNotPermitted，连授权对话框都不弹；.command 文件是
    LaunchServices document-open，没有 TCC 门槛）
    .command 文件首行 `rm -f $0` 自删；末尾 `exec bash -l` 保持窗口
    mkdir -p ~/.cache/my-calendar/worktrees/
    → git -C <origin_cwd> fetch origin <branch>
    → git -C <origin_cwd> worktree add -b mycalfix/<branch>-<ts>
        ~/.cache/my-calendar/worktrees/<owner>__<repo>__<branch>__<ts>  origin/<branch>
    → cd <worktree_dir> → claude '<rendered prompt>'
  - 用临时 worktree（不在 origin_cwd 上 git switch），主 checkout 的 WIP 完全不受打扰；
    claude 在 worktree 里改完用 `git push origin HEAD:<branch>` 推回原 PR 分支更新原 PR；
    fix_prompt.md 末尾让 claude 打印 `git worktree remove <worktree_dir>` 让用户决定何时清理
       ↓
  claude 交互模式起来，第一条消息已经是 fix prompt，订阅生效（不是 -p 走 API key）
```

### 触发条件（pr_watcher 里）

`build_event` 根据 codex verdict 决定要不要提供 MyCalFix 入口。注意：**不要**把 `mycalfix://` 放进 `EKEvent.url`；iOS Calendar 会把自定义 scheme 渲染成误导性的"打电话"动作。MyCalFix 链接只放在事件描述里。

| verdict | EKEvent.url | 描述里贴 MyCalFix 链接 / paste-ready 命令？ |
|---|---|---|
| ✅ 可以合并 | None | 否（不需要修复） |
| ⚠️ 修正后可合并 | None | 是 |
| ❌ 暂不可合并 | None | 是 |
| 🤖 fallback | None | 否（解析不出 verdict，可能 codex 自己跑挂了） |

### 关键文件

| 路径 | 作用 |
|---|---|
| `scripts/fix_prompt.md` | 修复 prompt 模板（含 `{pr_url}` / `{comment_url}` / `{branch}` / `{comment_body_path}` 占位）。第一步优先读 `{comment_body_path}` 指向的本地缓存文件（pr_watcher 预取，无网络），缓存缺失再退到 `gh api` 兜底。硬约束包括：diff >1000 行 abort、只改 review 点名的地方、跑项目自检、commit + push 同分支不要 --force |
| `scripts/launch_fix.sh` | URL handler 本体（repo 里的"源"；install 时被复制进 .app）。每次点击弹 osascript 对话框选 **Yolo / Interactive / Cancel**，默认按钮 Interactive。`MYCALFIX_MODE=yolo\|interactive\|cancel` env var 可跳过对话框（测试 / 脚本化场景用）。所有 URL 都会落到 `~/Library/Logs/MyCalFix/launch_fix.log` 方便排错 |
| `scripts/migrate_pr_event_urls.py` | 一次性迁移旧 PR 日历事件：把遗留在 `EKEvent.url` 里的 `mycalfix://` 清空，并补到事件描述里，避免 iOS 日历把自定义 scheme 误显示成"打电话" |
| `app/MyCalFix/main.applescript` | AppleScript 源（自包含；运行时用 `path to me` 找 `Contents/Resources/launch_fix.sh`） |
| `scripts/install_app.sh` | osacompile + plutil 设 `CFBundleURLTypes` + `LSUIElement=true`（无 Dock 图标）+ 把 `launch_fix.sh` / `parse_fix_url.py` / `fix_prompt.md` 复制进 `Contents/Resources/`（少一个就 abort）+ 安装时 smoke-test bundled parser + `xattr -dr com.apple.quarantine` + `lsregister -f` + `tccutil reset All <bundle-id>`（清旧 TCC 决定） |
| `~/Applications/MyCalFix.app` | 部署后的 .app；`com.wuyupeng.mycalfix` bundle id，注册 `mycalfix:` scheme；`Contents/Resources/` 内含 bundled `launch_fix.sh` + `parse_fix_url.py` + `fix_prompt.md` |
| `~/.cache/my-calendar/fix-comments/<comment_id>.md` | pr_watcher 预取的 codex review comment body（option E）。launch_fix.sh 把这个路径作为 `{comment_body_path}` 喂给 fix_prompt.md，claude 用 Read 工具读它而不是 `gh api` 跑网络拉一遍。Approve 对话框因此能显示具体被读的文件名，且 comment 后续被编辑也不会污染本次会话 |
| `~/Library/Logs/MyCalFix/launch_fix.log` | 每次 URL 触发的解析参数 + Terminal 启动状况 |

### 手动入口

```bash
# 第一次安装 / 每次改 launch_fix.sh / fix_prompt.md / main.applescript 后重装
# （三个文件都被复制进 .app bundle，改了源不重装 .app 不会生效）
bash scripts/install_app.sh

# 验证 .app 已注册 mycalfix scheme
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -dump | grep -A2 mycalfix:

# 手动触发一次（无 .app 也能跑，直接调脚本）
bash scripts/launch_fix.sh 'mycalfix://fix?repo=foo%2Fbar&branch=main&comment=https%3A%2F%2Fgithub.com%2Ffoo%2Fbar%2Fpull%2F1%23issuecomment-1&pr=https%3A%2F%2Fgithub.com%2Ffoo%2Fbar%2Fpull%2F1&origin_cwd=/path/to/repo'

# 模拟 .app 路径（经过 LaunchServices 派发）
open 'mycalfix://fix?repo=foo%2Fbar&branch=main&comment=https%3A%2F%2Fgithub.com%2Ffoo%2Fbar%2Fpull%2F1%23issuecomment-1&pr=https%3A%2F%2Fgithub.com%2Ffoo%2Fbar%2Fpull%2F1&origin_cwd=/path/to/repo'
```

### 没有 origin_cwd 的事件

launchd 兜底路径触发的评论（比如安装后新 PR 的首次漏网 review，或网页/异机/bot 路径产生新 commit）没经过 pre-push hook，`pr_state.json` 里可能没有 `origin_cwd`。这种事件：

- 描述里的 MyCalFix 链接还是有效的，只是少了 `origin_cwd` 参数
- launcher 会弹一个 osascript 文件夹选择器让用户手动定位
- 描述里贴的 paste-ready 命令会显示 `<填入本地 repo 路径>` 占位 + 一段"⚠️ origin_cwd 未知"提示
- 一旦用户本地 push 同 PR 一次，pre-push hook 会把 `origin_cwd` 回写到 state + 上一次 review 的 `.meta.json` 里

### 调试

- `tail -f ~/Library/Logs/MyCalFix/launch_fix.log` 看每次 URL 被怎么解析的，最末尾会看到 `launching via .command: /tmp/mycalfix.xxxx.command`
- 旧事件在 iOS 日历仍显示"打电话"：从有日历权限的 Terminal 跑 `.venv/bin/python scripts/migrate_pr_event_urls.py`，清掉遗留的 `EKEvent.url`
- 改了 `launch_fix.sh` / `fix_prompt.md` / `main.applescript` **都**必须 `bash scripts/install_app.sh` 重装——三个文件都被复制进 bundle，repo 里的源只是模板
- 若看到 EPERM "Operation not permitted (126)"：bundled launcher 路径有问题或 .app 没装好；先 `ls ~/Applications/MyCalFix.app/Contents/Resources/` 确认 `launch_fix.sh` + `fix_prompt.md` 都在
- Gatekeeper 第一次警告：installer 已经做了 `xattr -dr com.apple.quarantine`，理论上不会再弹；如果还弹，**右键 → 打开**，之后永久放行
- `claude` 命令找不到：.command 文件里的 `exec bash -l` 起的是 login shell，PATH 用 shell rc 加载的。如果你的 `claude` 装在 `~/bin` 或自定义 npm prefix，确认它在 `.zshrc` / `.bash_profile` 里被加进 PATH
- Terminal 弹了但 git fetch/checkout 失败：检查 `origin_cwd` 是不是对的 repo、分支名是否真的存在、远端是否能访问。**注意**：launcher 不再做 `git rev-parse` 预校验（见上面"on URL → launch_fix"小节），路径错误现在只能从 Terminal 输出里发现
- Terminal **没弹**（点了链接没反应）：看日志最后一行是不是 `Terminal launched OK`。如果是但窗口没出现，可能 Terminal.app 被禁用或非默认 .command 处理器；用 `duti -d com.apple.Terminal command` 或在 Finder 右键 → 显示简介 → 打开方式重置 .command 绑定

### 单元测试覆盖

`scripts/test_pr_watcher.py` 覆盖：

- `_build_fix_url`：有 origin_cwd / 无 origin_cwd / 缺 head_branch / 缺 comment_url 四种情形
- `build_event`：verdict 是 ❌/⚠️ 时 `EKEvent.url` 仍为 None（避免 iOS Calendar 误显示"打电话"），描述里含 MyCalFix 链接 / `open 'mycalfix://...'` / paste-ready 命令；verdict 是 ✅ 时无修复入口区块；origin_cwd 缺失时 paste 命令带 `<填入本地 repo 路径>` 占位
- `ParseFixUrlTests`：URL 解析器拒绝 wrong scheme / wrong action / non-github pr / repo mismatch / 控制字符等
- `CacheCommentBodyTests`：option E 契约——`cache_comment_body()` 把 codex review body 写到 `~/.cache/my-calendar/fix-comments/<comment_id>.md`，URL 缺 `#issuecomment-<id>` fragment / body 为空 / URL 为空都返回 None
- `FixPromptUsesLocalCommentBodyTests`：fix_prompt.md 必须含 `{comment_body_path}` 占位符，且本地路径段要排在 `gh api` 兜底段之前（确保 claude 优先读本地），同时仍保留 gh api 兜底（老日历事件无缓存时仍能跑）
- `LaunchFixCommandFileRenderTests.test_command_file_contains_renderer_output_yolo_mode`：`MYCALFIX_MODE=yolo` 时渲染出的 .command body 必须含 `claude --dangerously-skip-permissions '...'`
- `LaunchFixCommandFileRenderTests.test_command_file_omits_yolo_flag_in_interactive_mode`：`MYCALFIX_MODE=interactive` 时 .command body **必须不含** `--dangerously-skip-permissions`——这是 option C 的契约
- `LaunchFixCommandFileRenderTests.test_launcher_aborts_when_mycalfix_mode_cancel`：`MYCALFIX_MODE=cancel` 时 launcher 退出非零且不会调到 `open -a Terminal`
- `InstallAppBundleManifestTests`：静态读 `install_app.sh` 校验 `launch_fix.sh` 引用的每个 `$HERE/<helper>`（`parse_fix_url.py` / `fix_prompt.md`）都在 bundle 复制清单里；同时校验 `mycalfix_config.py` 已经从 launcher、installer 与磁盘上**全部**删除（防止哪一侧偷偷加回来）

`launch_fix.sh` 末段的 `.command` 文件生成 + `open -a Terminal` 没有自动测试（依赖 macOS LaunchServices），靠手动 smoke：`bash scripts/launch_fix.sh 'mycalfix://...'` 直接跑（无 .app 也可），看 `~/Library/Logs/MyCalFix/launch_fix.log` 末尾打印的 `.command` 文件路径是否被 Terminal 读到（文件在 Terminal 启动时被 `rm -f $0` 自删）。

### 设计取舍

- **走 .app + URL scheme，不走 Shortcuts**：URL 稳定可版本化、可塞进 repo、不依赖 Shortcuts.app；缺点是要 osacompile 编译，installer 略复杂
- **走 `claude "<prompt>"` 交互模式，不走 `claude -p`**：`-p` 在某些环境会吃 `ANTHROPIC_API_KEY` 而不是订阅；交互式确认走订阅
- **MyCalFix 模式：per-click 对话框 + 预取 comment body（PR #30 codex review pushback 后的最终方案）**。短暂存在过"强制 yolo"版本（PR #30 头一版）被 codex 指出是 blocker：点一次日历链接 = 不可信 PR 内容驱动的无审批本机工具执行 / secret 读取 / 网络外传。这版方案两条同时上：
   - **C：per-click 对话框**。每次点击 mycalfix:// 链接，launch_fix.sh 用 osascript `display dialog` 弹一个 `Cancel / Yolo / Interactive` 三按钮窗，默认按钮 = Interactive（按回车选它）。yolo 不再是"可被遗忘的默认"，是用户主动按下的按钮。`MYCALFIX_MODE` env var 跳过对话框（脚本 / 测试 / 用户自己 export sticky preference 用）：`yolo` / `interactive` / `cancel` 三个值，未知值 / 空值都让对话框接管。osascript 失败 / 用户点 Cancel 都 abort，**不写 .command 文件、不调 `open -a Terminal`**。
   - **E：预取 codex review comment body 到本地缓存**。pr_watcher 在写完日历事件之前调 `cache_comment_body()`，把 codex 的整段 review body 写到 `~/.cache/my-calendar/fix-comments/<comment_id>.md`。launch_fix.sh 把这个路径作为 `{comment_body_path}` 渲染进 fix_prompt.md，claude 用 Read 工具读它而不是 `gh api` 跑网络拉一遍。两个效果：(a) Interactive 模式的 Approve 对话框会显示具体被读的文件名，用户能看出 claude 想读什么，而不是看到一条 prompt 注入可以重定向的 `gh api ...` shell 命令；(b) comment 内容在 review 完成时被冻结到磁盘——上面的 GitHub 评论后来被人编辑加了 prompt-injection payload 也污染不到这次会话。缓存缺失时（老日历事件 / 缓存被清）fix_prompt.md 有 `gh api` 兜底，老 URL 仍能用。
   - **剩余的风险，必须承认**：Yolo 按钮还在，被点了就还是无审批执行。`git worktree` 只隔离 git checkout 不限制 Claude Code 读 `~/.ssh` / `~/.config` 或改写 worktree 外文件，`fix_prompt.md` 的约束不是安全边界。option C 的设计选择：让 yolo 是**显式 per-session 决定**而不是默认值，把"你是否真的想给这次会话无审批"这个问题摆到每次点击的 critical path 上。
   - **辅助工程边界（任何模式都成立）**：(a) worktree 一次性隔离在 `~/.cache/my-calendar/worktrees/`，改坏一删就回去；(b) `.command` 在 fetch/worktree-add 之前已经校验 `git remote get-url origin` 与 URL 的 repo 一致，push 推不到错的 remote；(c) `fix_prompt.md` 硬约束 diff >1000 行 abort、只改 review 点名处、不 --force push。
- **持续修复直到通过（用户要求）由原会话来做（2026-11-24 起）**：11-13 起曾由 watcher 在 ❌/⚠️ 后以 `MYCALFIX_MODE=yolo` 调 `launch_fix.sh` 在新 Terminal 里修，结果和原会话重复修、基于旧提交推不上去，已删（见"评审不过谁来修"）。现在 `/pr` 让原会话等评审 → 修 → 推 → 再等，5 轮封顶。日历里的 MyCalFix 链接仍是人工入口，点击时照旧弹 Yolo / Interactive / Cancel
- **默认 Terminal 不侦测 iTerm2**：减少配置面；用户用 iTerm2 想接管，改 launch_fix.sh 末尾的 `open -a Terminal` 为 `open -a iTerm` 即可（记得改完重装 .app）
- **用 `.command` 文件 + `open -a Terminal`，不用 `osascript do script Terminal`**：osascript do script 走 AppleEvents (Automation TCC)，未签名 osacompile 应用经常被静默拒绝 -1743 errAEEventNotPermitted，连授权对话框都不弹。`.command` 是 LaunchServices 文档打开，没有 TCC 门槛，第一次点链接就能用。.command 文件首行 `rm -f $0` 自删避免堆积
- **`launch_fix.sh` 不做 `git rev-parse` 校验 origin_cwd**：launcher 跑在 .app 的 TCC 沙箱里，`git -C ~/Desktop/<repo>` 会 EPERM（即使 Info.plist 声明了 `NSDesktopFolderUsageDescription`，一旦 TCC 库记下 deny 就不再弹框，重装 .app 也不清）。校验会把每次点击都打去 picker，违背"URL 里给的路径应该被用上"的语义。URL 来源是本地 pre-push hook，攻击面≈0，直接信任。路径错了在 Terminal 里 `git -C <wrong> fetch` 失败，用户能看到
- **install_app.sh 末尾 `tccutil reset All <bundle-id>`**：清掉旧 TCC 决定，避免老版本 .app 留下的 deny 状态污染新版。tccutil 没有记录可清时返回非零，无视即可
- **launcher + parser + prompt 都打包进 .app bundle（`Contents/Resources/`）**：早期版本是 `__LAUNCHER_PATH__` 占位 + 指向 repo 内绝对路径，但若 repo 在 `~/Desktop` / `~/Documents` / `~/Downloads` 这类 macOS TCC 受保护目录下，.app 跑 bundled launcher 会直接 `EPERM (126)`（Info.plist 里也没声明 `NSDesktopFolderUsageDescription`，弹不出权限对话框）。把脚本和 prompt 搬进 bundle 内部后，.app 读自己 bundle 里的资源不受 TCC 管，问题彻底消失。代价是改任意一个源文件都要 `bash scripts/install_app.sh` 重装一次（installer 重新复制）。**bundle 清单与 launch_fix.sh 的 `$HERE/...` 依赖必须保持一致**——任何 helper 漏打包都会让 launch_fix.sh 启动时 abort。`install_app.sh` 装完会跑 bundled parser 的 smoke 测试，`scripts/test_pr_watcher.py::InstallAppBundleManifestTests` 在 CI/单测层面用 regex 静态校验 `install_app.sh` 里每个 helper 都有对应的 `cp <var> "$RESOURCES/<helper>"` 行；同时锁住"`mycalfix_config.py` 已经被删除"这条约定，防止某次回滚悄悄把它装回去（旧版本里它强制 yolo，会绕过 per-click 对话框）
- **log 写 `~/Library/Logs/MyCalFix/`，不写 repo `logs/`**：同一原因——bundled launcher 是 .app 的子进程，写 Desktop 下 `logs/` 也会 EPERM。`~/Library/Logs/` 是 Apple 文档化的应用日志位置，不受 TCC 管
- **`LSUIElement=true`**：MyCalFix 是一次性 URL handler，不该出现在 Dock / 应用切换器里
- **prompt 里硬约束 "diff >1000 行 abort"**：safeguard，防止 claude 被 prompt injection 或误解 review 拐去做大重构
