#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
主入口文件 - 启动Flask API服务
"""
import warnings
warnings.filterwarnings('ignore')

from api.app import app
from config.settings import Settings


def main():
    print("=" * 60)
    print("分布式地质科学计算平台 - API服务")
    print("=" * 60)
    print(f"服务地址: http://{Settings.FLASK_HOST}:{Settings.FLASK_PORT}")
    print(f"数据输入目录: {Settings.DATA_INPUT_DIR}")
    print(f"数据输出目录: {Settings.DATA_OUTPUT_DIR}")
    print(f"Broker: {Settings.CELERY_BROKER_URL}")
    print("=" * 60)
    print("提示: 请确保Redis服务已启动，Celery worker已运行")
    print("启动worker命令: python celery_worker.py")
    print("=" * 60)

    app.run(
        host=Settings.FLASK_HOST,
        port=Settings.FLASK_PORT,
        debug=True
    )


if __name__ == '__main__':
    main()
