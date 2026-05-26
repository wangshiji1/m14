@echo off
chcp 65001 >nul
echo ========================================
echo 分布式地质科学计算平台 - 快速启动
echo ========================================
echo.

echo [1/4] 检查 Python 环境...
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Python，请先安装 Python 3.8+
    pause
    exit /b 1
)
echo [OK] Python 环境正常
echo.

echo [2/4] 检查依赖安装...
python -c "import flask" >nul 2>&1
if errorlevel 1 (
    echo [提示] 正在安装依赖包...
    pip install -r requirements.txt
) else (
    echo [OK] 依赖已安装
)
echo.

echo [3/4] 检查 Redis 服务...
python -c "import redis; r=redis.Redis(host='localhost',port=6379); r.ping()" >nul 2>&1
if errorlevel 1 (
    echo [警告] 未检测到 Redis 服务，请先启动 Redis
    echo        Windows 可下载 Redis 或使用 Docker:
    echo        docker run -d -p 6379:6379 redis
) else (
    echo [OK] Redis 服务正常
)
echo.

echo [4/4] 启动服务...
echo ========================================
echo 请按顺序执行以下命令（在不同终端窗口）：
echo.
echo 1. 启动 Celery Worker:
echo    python celery_worker.py
echo.
echo 2. 启动 API 服务:
echo    python run.py
echo.
echo 3. 访问前端界面:
echo    http://localhost:5000
echo.
echo 示例数据位置: data\input\sample_data.csv
echo ========================================
echo.

set /p choice="是否直接启动 API 服务? (y/n): "
if /i "%choice%"=="y" (
    echo 正在启动 API 服务...
    python run.py
) else (
    echo 请手动启动服务。
    pause
)
