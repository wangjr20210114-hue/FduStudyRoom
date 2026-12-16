# GitHub 六人协作

## 输入

| 成员说 | Global 执行 |
| --- | --- |
| 启动六人并行开发，做完提交 GitHub | 组长用 `start --all`，按返回值派单。 |
| 继续我的需求，完成后提交 GitHub | 用 `start` 领取或恢复本人的单。默认先后端再前端。 |
| 做我负责的 RES-01 前端 | 用 `start --layer frontend --requirements RES-01`。 |
| 提交我的工作单 | 找到已挂接的原单，进入 Stage 5。 |
| 看六人分工或进度 | 组长用 `plan --all`，成员用 `plan`。有单再查 `status`，不预留、不推送。 |

以下命令由助手执行。记 `G` 为项目根目录下的 `python -X utf8 -B scripts/github_team.py`，`T` 为 `python -X utf8 -B scripts/team.py`。使用本机实际的 Python 3.10+ 路径。

## Stage 1　定位项目和账号

1. **固定目标**为 `wangjr20210114-hue/FduStudyRoom` 的 `codex/six-workflow`。若当前项目缺少入口或位于其他分支，先找已有专用检出。没有时执行 `gh repo clone wangjr20210114-hue/FduStudyRoom <新的空目录> -- --branch codex/six-workflow`。保留原项目、分支和未提交改动。使用该分支内的技能和脚本。
2. 核对 `AGENTS.md`、`spec/modules.json`、`spec/requirements.json`、`spec/github-team.json`。命令根据 `gh` 当前账号、数字 ID 和仓库写权限选分工。缺工具按[主机准备](host.md)处理，首次登录由本人完成 GitHub 浏览器授权。**不读成员包，不找访问码，不调用缓冲站或 Gitee**。
3. 只查进度到此执行查询。实际开发前先用 `T container-info` 检查容器，首次准备或缺依赖用 `G prepare`。六人共用一次主机准备，各单独立运行。保留旧环境和证据。

查询范围是本机工作单和本地分支历史。`busy=true` 表示其他人正在此检出工作，组长只能查看分工。异地成员未推送的进度留在各自电脑。汇总远端进度时另查该分支的 GitHub 提交和 Actions。

## Stage 2　分派工作单

- 按输入执行一次 `G start` 或 `G start --all`。无在办单时工具只允许干净的专用分支快进。每位成员一份独立检出、一个模块、一层、一份收据。显式指定完整需求时只在个人入口加 `--requirements`。
- 逐行处理 `jobs`。**有一人受阻仍继续其余单**。`error` 记录原因，空需求跳过。`launch=false` 且有会话就接回它。只有预留时先核实是否已启动，禁止重复派发。
- 历史直交提交按模块和层去重。目录的 pending 仅表示待核验。对照代码、场景和证据检查已有功能，已满足的功能保持原实现。集成依赖缺失只阻塞相关场景。

## Stage 3　并行启动 Single

1. 对每个 `launch=true` 的工作单分别开一个全新上下文的 Codex 子会话。先派完可用并发名额再等待，**最多六路**。客户端并发额度不足时按空位补派，未启动的工作单保留预留。不得把六个模块交给同一个 Single。
2. 传给 Single 的内容如下。只传该单信息，不传凭据。

```text
执行 GitHub 直交单 <workflow>，分工 <slot>/<module>/<layer>，需求 <requirements>。
控制项目 <project>，独立工作区 <worktree>，基线 <base>，依赖 <integration_dependencies>。
按 <项目>/.agents/skills/campus-global/references/single.md 的 Stage 1–4 工作。
从 <next> 继续。模块容器内实现和测试。阶段完成就存证。回报阻塞、证据路径及提交标题和分点。
不得自行另开工作单、使用成员的 Git 凭据或推送。Global 负责交付。
```

3. 每收到一个真实会话 ID 就立即执行 `G attach --run <单号> --ticket <ticket> --session <会话ID>`。不得填占位 ID。按 `G status --run <单号>` 核对。中断时只续原会话。确认没有启动或原会话确已结束，才能 `G release --run <单号> --ticket <ticket>` 并重新派发。

## Stage 4　核对阶段证据

- Single 已有工作区。运行 `T sandbox --worktree <工作区> --start`，不用旧的 worktree、plan、workflow、submit 命令。检查模块容器中只有授权路径可写。
- 依照[工作单阶段](stages/campus-workflow/guide.md)的 Stage 2–8 跑基线、需求与界面映射、等价类、RED → GREEN → REFACTOR、变异、回归和构建。按[检查点协议](stages/campus-workflow/references/execution.md)用 `T workflow-checkpoint` 登记每步，收据存至该工作区的 `.campus/tdd.local`。缺条件用 `T workflow-block` 记录，继续无依赖项。
- Global 依据实际检查点复核，归还需要补测的单。不同成员独立推进，不必等最慢的一人再提交。需要人工判断和验收时保留原话和依据。

## Stage 5　一次提交

仅当 `G status --run <单号>` 的 `next.stage` 为 `upload` 时执行一次：

```text
G submit --run <单号> --type feat --summary "<标题>" --detail "<改动>" --detail "<验证>"
```

根据改动选 feat、fix、refactor 或 test。单独执行 `G submit --run <单号>` 可沿用默认收据与需求标题。工具校验本单、授权路径、测试源文件和收据，使用临时索引生成差异，直接推送共享分支并回读提交号。**组长代跑用组长账号署名，成员本人操作用本人账号署名**。

不同路径并发可有限重试。网络中断后沿用原单和原说明重试。重叠改动或分支分叉交人处理，禁止强推、自动解决冲突和自动合并。成功后确认 Single 结束，再释放预留。

## Stage 6　核对交付

读取 `gh run list -R wangjr20210114-hue/FduStudyRoom --branch codex/six-workflow --commit <SHA>`。区分已推送、CI 通过、体验站已更新、已由更新提交替代。上线需核对部署任务和 `https://studyroom.seatraces.com/version.json` 的实际版本。

每个模块一行，列出负责人、实际操作者、工作单、会话、最后检查点、提交链接、CI、部署和受阻原因。GitHub 提交不代表人工验收。未成功的步骤保留恢复位置。
