# 六人协作分支

团队使用 [codex/six-workflow](https://github.com/wangjr20210114-hue/FduStudyRoom/tree/codex/six-workflow) 的 [campus-global](../../.agents/skills/campus-global/SKILL.md)。在 Codex 中打开该分支，首次使用由本人登录 GitHub。无需共享账号、令牌或缓冲站访问码。

| 使用者 | 在 Codex 中输入 |
| --- | --- |
| 组长查看分工 | `$campus-global 查看六人分工和进度` |
| 组长在一台电脑上调度 | `$campus-global 启动六人并行开发，完成后提交 GitHub` |
| 每名成员在自己电脑上开发 | `$campus-global 继续我的需求，完成后提交 GitHub` |
| 只提交已通过回归的工作单 | `$campus-global 提交我的工作单到 GitHub` |

## 初始分工

| 代号 | GitHub | 负责范围 |
| --- | --- | --- |
| A | wangjr20210114-hue | M01 账号、角色、系统配置和全局调度 |
| B | Zhangjiajin0522 | M02 教室、座位和占用 |
| C | QSTHB | M03 座位预约、签到和违约 |
| D | Monthlyaway | M04 整教室申请和审批 |
| E | xht03 | M05 报修、维修和验收 |
| F | YpuRbeaut14 | M06 通知、审计和统计 |

每个成员兼顾前后端。调整分工时，由协调人同步评审 [成员清单](../../spec/github-team.json) 和 [身份校验](../../tools/team/github_identity.py) 的数字 ID 顺序。

## 选一种协作方式

- **组长代跑**。Global 为六个模块并行准备独立工作区，按客户端空闲名额启动 Single。每份提交署名为实际登录的组长。
- **六人各自运行**。每人只领取本人模块。GitHub 上的提交由各自账号推送。成员在不同电脑工作时，派单锁、未提交进度和测试原始记录保存在各自本机。通过共享分支查看已推送的提交和 CI。不要让两种方式同时领取同一模块。

## 交付边界

本次为 2026-12-16 协调人对公共工作流的变更。保留 Windows 原生 Docker、WSL 和 macOS 本机 Docker 的环境选择，新增 [分派和恢复](../../.agents/skills/campus-global/references/github-direct.md)、[工作单入口](../../scripts/github_team.py) 和 [发布工具](../../tools/team/github_publish.py)。原缓冲站流程仍供旧工作单使用。

1. 直交入口校验 GitHub 账号、仓库写权限、模块、工作单和会话。代码在各自的模块容器内开发和验证。
2. 工作单需要基线、需求映射、测试设计、TDD、变异、回归和构建证据。发布只上传允许路径的差异，提交说明带需求 ID、工作单号和证据摘要，原始记录留在本机。
3. 多人同时交付时，工具只重放路径互不重叠、差异一致的提交。重叠、历史分叉、权限不足或无法确认推送结果时保留现场，不强推。
4. 本模式不调用缓冲站，不同步 Gitee。产品 CI 成功后沿用华为体验站的自动更新规则，正式生产仍需人工审批。

工作流约束仅覆盖通过该工具提交的改动。持有仓库写权限的人仍可使用普通 Git 命令。分支上的 GitHub Actions 负责推送后的验证。

## 回归验证

`python -B -m unittest discover -s tests/team -p "test_github*.py" -v` 覆盖名单、并发派单、恢复、路径与证据校验、六路并发推送、冲突和重复提交。测试使用临时仓库和模拟身份，不写真实远端。
