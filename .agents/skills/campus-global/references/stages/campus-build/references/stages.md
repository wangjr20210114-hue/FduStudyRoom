# 构建细则

### Stage 1　定位源码

读取工作区的 `AGENTS.md` 和模块清单，确认目标是主应用或缓冲站。记录当前提交和工作树状态。

### Stage 2　检查宿主

- 核对操作系统、架构、磁盘和端口归属。
- 检查 CodeArts、VS Code 或 IDEA。未检测到 IDE 时，请成员确认。

### Stage 3　补齐工具

- 检查 Git、Python 3.12+、Node 24 和 Java 21。优先使用项目内工具和已有兼容版本。
- 缺项从受信源下载，校验 SHA-256 后安全解包。Git 使用系统包管理器或官方安装包。[Git](https://git-scm.com/downloads)、[Node.js](https://nodejs.org/en/download)、[Temurin](https://adoptium.net/installation/ci-scripts)

### Stage 4　检查 Docker

验证 Docker、Compose 和引擎。复用已有 WSL 引擎，缺引擎时使用官方工具。虚拟化、重启或许可仍待处理时，记录受阻项。[Docker 安装文档](https://docs.docker.com/desktop/setup/install/)

### Stage 5　核对版本

- 核对源码、技术栈与锁文件。只在干净工作树上做 `--ff-only` 更新。禁止因宿主平台差异改写锁文件。
- 宿主 Git 按进程启用长路径，限制 HTTP 和 pack 内存，保留精确路径信任和宿主认证助手。禁止修改全局 Git 配置。
- Windows 工作树子进程使用 `policy.git` / `git_run`，由工具建立一次性配置，包含原 global 配置并覆盖 longpaths，命令结束后删除。无法查询全局配置路径时提示升级 Git。失败时查看 `.campus/git-diagnostics/` 私有脱敏诊断，冲突交人处理。

### Stage 6　准备配置

- 将本机配置、独立密码、共享服务认证键及可选的初始管理员配置保存在 `.campus/` 或已忽略的环境文件。
- 为当前工作区分配独立测试库和测试邮箱，端口只绑定本机。禁止测试连接业务库。

### Stage 7　构建验证

1. 安装锁定的前端依赖。宿主与容器按操作系统分开缓存。成员沙箱仅原子校验和修复本层私有缓存，后端用镜像内 Maven 缓存，前端用镜像内 `node_modules`。禁止挂载共享可写缓存或下载新增公共依赖。
2. 等待测试数据库和邮箱健康。构建主应用时，先打包当前流程服务供身份黑盒测试使用，再执行完整验证。禁止在测试内递归运行 Maven 或提交 JAR。
3. 按目标执行后端 Maven Wrapper `verify`，以及前端测试、类型检查和构建。Windows 使用 Maven Wrapper 的 cmd 入口，macOS/Linux 通过 sh 调用。
4. 成功或失败均只释放本工作区的验证容器，保留数据卷和日志。**只构建时直接进入 Stage 10。**

### Stage 8　准备数据库

启动使用独立持久卷的 PostgreSQL，等待就绪。核验 Flyway 按模块记录的迁移历史。正式种子与演示业务记录分开。

### Stage 9　启动服务

通过隐藏的后台进程启动已实现的服务和前端，记录私有日志。禁止占用其他项目的端口。

### Stage 10　验证与交接

- 已启动时执行健康检查和 API 冒烟，输出实际地址、版本与日志位置。只构建时报告构建结果和未启动状态。
- 失败时保留出错阶段、受阻项和持久化数据。
