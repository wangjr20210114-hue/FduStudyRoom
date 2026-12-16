---
name: campus-build
description: 在 Windows 或 macOS 检查并补齐 FduStudyRoom 环境，构建或启动主应用、协作缓冲站。
---

# 环境构建

## 执行条件与输入

用户要求准备环境、构建或运行，或由总流程调用。读取 `AGENTS.md`、模块清单和[构建细则](references/stages.md)。输入为项目目录、目标（主应用或缓冲站）和是否启动；自动检测其余环境信息。

## 执行过程

主应用运行 `python scripts/team.py build --install --start`。缓冲站由协调人完成 `init-buffer` 后，运行 `python scripts/team.py build --buffer --install --start`。**只构建时去掉 `--start`，完成 Stage 7 后直接到 Stage 10。**

### Stage 1　定位源码

找到含 `spec/modules.json` 和 `scripts/team.py` 的项目根目录，记录提交号和未提交改动。缺源码时从 `https://gitee.com/wangjr2021/fdu-study-room.git` 克隆到空闲目录，确认包含所需基线。

### Stage 2　检查宿主

- 核对操作系统、架构、可用磁盘和端口归属。
- 检测 IDE。**未检测到时，提示安装或请成员确认。**

### Stage 3　补齐工具

- 缺 Python 时，用 `scripts/build.ps1` 或 `sh scripts/build.sh` 引导安装。
- 核对 Git、Python 3.12+、Node 24 和 Java 21。复用兼容版本，缺项从受信源下载并校验摘要。保留系统默认 Java。

### Stage 4　检查 Docker

验证 CLI、Compose、引擎和所需隔离能力。已有 WSL 引擎可复用。若需接受许可、启用虚拟化、重启或授权，列出人工操作和复检方法。

### Stage 5　核对版本

- 核对技术栈、锁文件和 Maven Wrapper。
- **只有干净工作树才可执行指定的 `git pull --ff-only`。** 保留未提交改动，冲突交人处理。
- Windows UNC 路径优先用稳定映射或本机目录，避开已占盘符。

### Stage 6　准备配置

- 复用或生成本机私有配置。缓冲站成员配置由协调人维护。
- 测试使用独立 PostgreSQL 和测试邮箱，端口仅绑定本机。业务库和缓冲站库隔离。

### Stage 7　构建验证

1. 安装锁定依赖，等待测试服务健康，按[构建细则](references/stages.md)准备黑盒测试依赖。
2. 执行后端验证，以及前端测试、类型检查和构建。
3. 无论结果如何，只释放本工作区的测试容器，保留卷和私有日志。**构建失败时停止，禁止启动服务。**

### Stage 8　准备数据库

需要启动时，复用持久卷并等待数据库就绪。核验 Flyway 迁移和模块历史，正式种子与演示数据分开。

### Stage 9　启动服务

启动或复用本项目进程，隐藏后台窗口并记录私有日志。不得停止其他项目或重置数据库。

### Stage 10　验证与交接

- **已启动**：执行目标健康检查和 API 冒烟测试，报告可访问地址。
- **只构建**：报告构建结果，标明服务未启动。

## 输出与完成条件

逐阶段给出 PASS、FAIL、ERROR、BLOCKED 或 NOT_RUN，并附依据、版本和日志位置。构建以当前版本测试、类型检查和产物为准；启动还需给出实际通过健康检查的地址。人工操作、未验证平台和外部受阻项分别列出。
