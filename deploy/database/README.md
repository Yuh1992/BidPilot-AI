# BidPilot 本地开发库

从项目根目录使用 PowerShell。使用 Docker Desktop 的 `desktop-linux` 引擎，保留 Windows 上的 MySQL 3306、PostgreSQL 5432 以及 WSL Debian 引擎。

| 连接项 | 值 |
| --- | --- |
| 主机 | 127.0.0.1 |
| 端口 | 15432 |
| 数据库 | bidpilot |
| 应用用户 | bidpilot_app |
| 默认模式 | app，随后查询 public 中的扩展 |
| 本地密码 | 根目录 .env 中的 BIDPILOT_APP_PASSWORD |
| SQLAlchemy | 从 .env 读取 DATABASE_URL，驱动为 psycopg 3 |
| 数据卷 | bidpilot_postgres_data |

## 初始化与启动

首次准备需要 Python 3.12 虚拟环境、uv 和 Docker Desktop。已准备好的机器只需在容器停止时运行启动命令。

```powershell
docker desktop start
.\deploy\database\init-env.ps1
.\.local\tools\Scripts\uv.exe pip install --python .venv/Scripts/python.exe -r deploy/database/requirements.txt
docker --context desktop-linux compose up -d --wait db
.\.venv\Scripts\python.exe deploy/database/check_db.py
```

初始化脚本仅在根目录没有 .env 时生成随机密码。已有数据卷的角色密码不会因编辑 .env 自动改变。保留与数据卷匹配的凭据，勿提交 .env，也不要公开包含环境变量的完整容器配置。

首次初始化空数据卷时由容器执行 01-init.sql，启用 vector 扩展并创建应用账号与 app 模式。应用账号能在 app 下建表，不能创建用户或数据库。业务表由后续迁移管理。检查脚本只使用临时表，回滚后再次核验。

## 日常使用

```powershell
docker --context desktop-linux compose ps
docker --context desktop-linux compose stop db
docker --context desktop-linux compose up -d --wait db
```

停止服务会保留数据卷。不要使用带有删除数据卷选项的清理命令。若 Docker 切换到其他引擎，请切回 desktop-linux 核对项目和数据卷。
