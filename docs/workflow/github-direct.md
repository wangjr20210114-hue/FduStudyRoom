# 最终版 · 一台电脑代跑，六人依次交付

[专用分支 codex/final](https://github.com/wangjr20210114-hue/FduStudyRoom/tree/codex/final) 使用 [campus-global](../../.agents/skills/campus-global/SKILL.md)。整个批次在组长的同一份检出中完成，保留 `.campus` 下的工作区、测试收据和交付队列。旧分支继续使用原有流程。

## 组长在 Codex 中说

```text
$campus-global 在本机代跑最终版，开启六个 Single，完成测试后暂存，先不推送。
```

组长只需登录自己的 Codex 和 GitHub。Global 为每个模块创建独立的工作单、工作区和容器。默认从后端开始，可在指令中指定前端。一个批次每个模块交付一份完整改动。先复验已经实现的行为，缺少证据时核对历史分析表和测试。没有真实差异时报告缺项，不能生成空提交。

```text
$campus-global 查看最终版交付队列，列出每一份的改动和下一位成员。
```

六份变更都通过测试并已暂存后才能开始推送。这一步还没有修改远端。第一份推送前可以撤回本地暂存并重测。交付开始后保持控制项目和基线不变，不要在该目录手动切分支、pull 或逐个复制文件。

## 成员在组长电脑上核对并授权

| 顺序 | 账号 | 分工 |
| --- | --- | --- |
| 1 · F | YpuRbeaut14 | M06 通知、邮件、审计和统计 |
| 2 · A | wangjr20210114-hue | M01 账号、角色和权限 |
| 3 · B | Zhangjiajin0522 | M02 教室、座位和占用 |
| 4 · C | QSTHB | M03 预约、签到和违约 |
| 5 · D | Monthlyaway | M04 整教室申请和审批 |
| 6 · E | xht03 | M05 报修、维修和验收 |

邮箱验证依赖通知服务。教室与座位管理依赖账号权限。预约、审批、报修三个模块之间可以并行，交付时按 C、D、E 固定顺序排列。

每次只由当前成员核对模块差异，再由本人授权本机 GitHub CLI。可以让 Codex 打开 GitHub 的浏览器授权流程。不要向组长或助手发送密码、令牌、验证码。共享电脑上使用完毕后，由本人退出临时登录。无需切换 Codex 账号。

```text
$campus-global 核对当前 GitHub 账号，只推送队首 F 的改动，完成后停下。
```

之后依次换成 A、B、C、D、E。工具检查 GitHub 数字 ID、仓库写权限、工作单、测试收据、变更摘要和远端父提交。实际开发者记录为 Git 作者，当前授权成员记录为提交者。GitHub Actions 保留触发推送的账号。失败后原人重试，已有回执的提交不会重复推送。若出现冲突或历史分叉，暂停交付，保留现场交由人处理。

## 发布条件

- 工具基线和前五次推送运行 CI，跳过华为部署。
- 第六次推送时检查批次基线、完整顺序、六份交付记录和推送身份。最终版本通过 CI 后自动更新 [华为体验站](https://studyroom.seatraces.com)。通过 [版本接口](https://studyroom.seatraces.com/version.json) 核对实际运行的提交号。
- 本分支不使用缓冲站，不写 Gitee，不合并到主分支。其他分支的原有体验站发布规则保持不变。

本次公共工作流变更由组长统一配置。详见[操作规程](../../.agents/skills/campus-global/references/github-direct.md)、[顺序交付](../../tools/team/final_delivery.py)和[部署检查](../../scripts/final_gate.py)。
