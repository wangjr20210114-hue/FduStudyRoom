# 最终版本机开发与成员交付

## 输入

| 用户说 | 执行范围 |
| --- | --- |
| 我来代跑最终版 | 组长在一台电脑上完成 Stage 1–5，停在本机队列。 |
| 查看交付顺序 | 执行 `G queue`，报告当前账号、缺项、下一位、已推送 SHA。 |
| 由 F 签收并推送 | 回读队列，核验本人授权，仅为 F 执行一次 Stage 6。 |
| 核对最终版部署 | 执行 Stage 7。 |

助手从专用检出根目录执行命令。下文 `G` 代表 `python -X utf8 -B scripts/github_team.py`，`T` 代表 `python -X utf8 -B scripts/team.py`。使用环境检查选出的 Python 绝对路径。

## Stage 1　准备一个控制项目

1. **固定仓库与分支**为 `wangjr20210114-hue/FduStudyRoom` 的 `codex/final`。优先复用已经包含工作单的专用检出。若不存在，用 `gh repo clone wangjr20210114-hue/FduStudyRoom <空目录> -- --branch codex/final`。保留其他分支和未提交改动。后续必须在同一个控制项目中操作。
2. 读取 `AGENTS.md`、`spec/modules.json`、`spec/requirements.json`、`spec/github-team.json`。开发期间仅组长本人登录 GitHub 和 Codex。无须队友账号。禁用成员包、缓冲站和 Gitee 流程。
3. 运行 `G plan --all`，只查进度时到此结束。开发前用 `T container-info` 核对环境，首次运行或缺依赖时执行 `G prepare`。缺少主机工具按[主机准备](host.md)处理。环境准备只执行一次。

## Stage 2　开单与恢复

- 运行 `G queue`。已有暂存或推送记录时先核实当前批次，禁止为同一模块另开同批交付单。若全部已推送就核查 CI。
- 用 `G start --all` 开单，默认后端优先。指定前端时用 `G start --all --layer frontend`。每批每模块一个层。没有在办单时只允许干净的专用检出快进。
- 逐行读取 jobs。遇到 error 记录原因，继续其他模块。`STAGED` 等待签收。已有 session 就续原会话。仅有预留时核实是否已启动，禁止重复派发。
- 目录的 pending 表示待核验。查已有代码、历史分析表和测试证据。已满足的功能复验后保留，外部依赖缺失只阻塞相关场景。

## Stage 3　并行启动 Single

1. 每个 `launch=true` 的工作单开一个全新上下文的独立 Codex 会话。先派完可用名额再等待，最多六路，客户端并发量较小时按空位补派。不得让一个 Single 兼任其他模块。
2. 只发本单信息，禁止传递任何账号凭据。

```text
执行最终版工作单 <workflow>，分工 <slot>/<module>/<layer>，需求 <requirements>。
控制项目 <project>，工作区 <worktree>，基线 <base>，依赖 <integration_dependencies>。
按 <项目>/.agents/skills/campus-global/references/single.md 的 Stage 1–4 工作。
从 <next> 继续。模块容器内实现和测试，阶段完成就存证。
回报阻塞、证据路径、标题和分点。不得另开工作单、操作成员 GitHub 身份或推送。
```

3. 取得每个真实会话 ID 后立即执行 `G attach --run <工作单> --ticket <ticket> --session <会话ID>`。用 `G status --run <工作单>` 核对。确认原会话结束或确实没有启动才能执行 `G release --run <工作单> --ticket <ticket>`。

## Stage 4　核对证据

- 运行 `T sandbox --worktree <工作区> --start`。核对容器仅挂载本层白名单为可写。不要调用成员包的 worktree、plan、workflow、submit。
- 复用[工作单阶段](stages/campus-workflow/guide.md)的 Stage 2–8。用 `T workflow-checkpoint` 保存 workspace、baseline、requirements、test-plan、tdd、regression。原始收据写入本单 `.campus/tdd.local`。按[检查点协议](stages/campus-workflow/references/execution.md)回报。
- 已满足的行为通过原产品完整测试、独立变异、回归和构建验证，使用记录器的 baseline_satisfied。实际缺失的行为遵守 RED → GREEN → REFACTOR。缺少条件用 `T workflow-block` 记录。禁止用冒烟测试替代整项验收。

## Stage 5　本机暂存

- 只有 `G status --run <工作单>` 返回 `next.stage=upload` 时，运行 `G stage --run <工作单> --type test --summary "<标题>" --detail "<实际改动>" --detail "<验证>"`。按实际选 feat、fix、refactor、test 等。旧别名 `G submit` 也只暂存。
- 核对 STAGED 和文件清单，确认 Single 已结束后释放预留。保留原检出、独立工作区和所有收据。首份推送前可执行 `G unstage --run <工作单>` 退回本机复验。
- **停在队列**。用 `G queue` 列出六个模块的负责人、变更、证据和下一位。缺项时给出原因。没有实际差异不造空提交，也不把旧提交改成别人的署名。

## Stage 6　每次仅交付一份

1. 只有用户明确开始该成员交付时执行。固定顺序为 **F → A → B → C → D → E**。F 提供通知与邮箱能力，A 提供权限，B 提供教室和座位，后三者依次交付。
2. 运行 `G queue`，展示下一位的标题、文件和摘要。成员本人核对改动并完成 GitHub 授权。需要切换时让本人在本机的 GitHub CLI 交互登录，避免使用他人的已保存登录冒充其授权。禁止索取密码、验证码、令牌或收集六人的密钥。
3. 核对 authenticated 与队首 login 一致，执行 `G push --slot <小写代号>`。固定开发者为真实作者，当前签收人为 Git 提交者。核对回执 SHA 和队列。不改本地控制项目的 HEAD，不用手工 pull、强推、合并或修冲突。
4. 等待下一人。网络中断时用原人、原槽位重试。分支被其他提交推进或文件变化则暂停，交人复核。使用共享电脑后由成员退出临时授权，切回组长本人。

## Stage 7　核对部署

按 SHA 查询 `gh run list -R wangjr20210114-hue/FduStudyRoom --branch codex/final --commit <SHA>`。基线和中间提交只验 CI。最后一份提交还要检查批次校验、部署任务、`https://studyroom.seatraces.com/version.json`、两个服务的健康状态与登录配置。分别报告已暂存、已推送、CI 和实际站点版本。
