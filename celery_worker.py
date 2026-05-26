#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Celery Worker Entry Point
启动Celery worker来处理分布式计算任务
"""
import sys
import warnings
warnings.filterwarnings('ignore')

from config.celery_config import celery_app


def start_worker(queues: list = None, concurrency: int = None):
    if queues is None:
        queues = ['preprocessing', 'computing', 'export', 'scheduling', 'celery']

    worker_kwargs = {
        'queues': queues,
        'loglevel': 'INFO',
        'pool': 'prefork'
    }

    if concurrency:
        worker_kwargs['concurrency'] = concurrency

    argv = [
        'worker',
        '--queues', ','.join(queues),
        '--loglevel', 'INFO',
        '-n', 'geological_worker@%h'
    ]

    if concurrency:
        argv.extend(['--concurrency', str(concurrency)])

    print(f"Starting Celery worker with queues: {queues}")
    print(f"Broker: {celery_app.conf.broker_url}")
    print(f"Result backend: {celery_app.conf.result_backend}")

    celery_app.worker_main(argv)


if __name__ == '__main__':
    queues = None
    concurrency = None

    if len(sys.argv) > 1:
        queues = sys.argv[1].split(',')
    if len(sys.argv) > 2:
        concurrency = int(sys.argv[2])

    start_worker(queues, concurrency)
