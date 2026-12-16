# 成员准备

在解压的个人包或已入组项目中定位 `.agents/skills/campus-global/scripts/join.py`。用本机 Python 3.12 以上版本调用该工具的 status 取得项目目录、代号、模块及上次准备结果。系统准备由助手按[宿主环境步骤](host.md)执行。

首次入组、从旧版入口升级或修复环境时，助手调用工具的 prepare，成员已明确账号时传入 --github 和用户名。工具从个人包取得冻结源码并检查成员的两个层。首次授权由成员在本人浏览器完成。

| 返回状态 | 接续动作 |
| --- | --- |
| GITHUB_LOGIN_REQUIRED | 助手启动 gh auth login 的 github.com 浏览器设备授权，协议选 https，成员在浏览器确认。 |
| CONFIRM_GITHUB_ACCOUNT | 在当前对话显示用户名，成员确认后带 --github 重试。 |
| GITHUB_ACCOUNT_MISMATCH | 切换到本人的已登录 GitHub 账号，再次核对数字 ID。 |
| INVITATION_PENDING | 保留已绑定账号，等待协调人执行机发放仓库邀请后重试。 |

以工具返回“项目就绪”为准。工具将统一入口安装到成员项目，将五个冻结阶段的校验副本放在项目 .campus/stage-skills 下。阶段内要求运行 install-skills --check 时，指定这个目录为 --skills-dir。重启后在同一目录恢复。
