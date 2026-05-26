import time
import threading
from typing import Dict, List, Optional, Any, Callable
from collections import defaultdict
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

from config import celery_app
from ..models.schemas import (
    TaskStatus, CalculationTask, TaskResult,
    CalculationType
)
from ..utils.helpers import generate_task_id, get_current_timestamp

HAS_CELERY = celery_app is not None


class TaskScheduler:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialize()
        return cls._instance

    def _initialize(self):
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._task_callbacks: Dict[str, List[Callable]] = defaultdict(list)
        self._status_callbacks: List[Callable] = []
        self._monitor_thread = None
        self._monitoring = False
        self._task_timeout = 3600
        self._stuck_check_interval = 30
        self._start_monitoring()

    def _start_monitoring(self):
        if self._monitoring:
            return

        self._monitoring = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_tasks, daemon=True
        )
        self._monitor_thread.start()

    def _monitor_tasks(self, interval: float = 5.0):
        while self._monitoring:
            try:
                for task_id, task_info in list(self._tasks.items()):
                    if task_info['status'] in [TaskStatus.PENDING, TaskStatus.RUNNING]:
                        self._update_task_status(task_id)
                        self._check_task_timeout(task_id)
            except Exception as e:
                print(f"Task monitoring error: {e}")

            time.sleep(interval)

    def _check_task_timeout(self, task_id: str):
        if task_id not in self._tasks:
            return

        task_info = self._tasks[task_id]
        if task_info['status'] not in [TaskStatus.PENDING, TaskStatus.RUNNING]:
            return

        try:
            created_at = datetime.fromisoformat(
                task_info['created_at'].replace('Z', '+00:00')
            )
            elapsed = (datetime.now() - created_at).total_seconds()

            if elapsed > self._task_timeout:
                task_info['status'] = TaskStatus.FAILED
                task_info['error_message'] = f"Task timed out after {self._task_timeout}s"
                task_info['completed_at'] = get_current_timestamp()
                task_info['updated_at'] = get_current_timestamp()
                self._trigger_callbacks(task_id, None, task_info['error_message'])
                self._trigger_status_callbacks(task_id, TaskStatus.FAILED)
        except Exception as e:
            print(f"Timeout check error for task {task_id}: {e}")

    def _update_task_status(self, task_id: str):
        if task_id not in self._tasks:
            return

        task_info = self._tasks[task_id]
        celery_task_id = task_info.get('celery_task_id')

        if HAS_CELERY and celery_task_id:
            try:
                async_result = celery_app.AsyncResult(celery_task_id)

                if async_result.state == 'PENDING':
                    new_status = TaskStatus.PENDING
                elif async_result.state == 'STARTED' or async_result.state == 'PROGRESS':
                    new_status = TaskStatus.RUNNING
                elif async_result.state == 'SUCCESS':
                    new_status = TaskStatus.COMPLETED
                    result = async_result.result
                    if isinstance(result, dict) and result.get('status') == TaskStatus.FAILED:
                        new_status = TaskStatus.FAILED
                        task_info['error_message'] = result.get('error_message', 'Task failed')
                    else:
                        task_info['result'] = result
                    task_info['completed_at'] = get_current_timestamp()
                    self._trigger_callbacks(task_id, result, None if new_status == TaskStatus.COMPLETED else task_info.get('error_message'))
                elif async_result.state == 'FAILURE':
                    new_status = TaskStatus.FAILED
                    task_info['error_message'] = str(async_result.info)
                    task_info['completed_at'] = get_current_timestamp()
                    self._trigger_callbacks(task_id, None, str(async_result.info))
                elif async_result.state == 'REVOKED':
                    new_status = TaskStatus.FAILED
                    task_info['error_message'] = 'Task was revoked'
                    task_info['completed_at'] = get_current_timestamp()
                    self._trigger_callbacks(task_id, None, 'Task was revoked')
                else:
                    new_status = TaskStatus.RUNNING

                if new_status != task_info['status']:
                    task_info['status'] = new_status
                    task_info['updated_at'] = get_current_timestamp()
                    self._trigger_status_callbacks(task_id, new_status)

            except Exception as e:
                print(f"Error updating task {task_id}: {e}")
        else:
            if 'result' in task_info and task_info['result'] is not None:
                result = task_info['result']
                if isinstance(result, dict):
                    if result.get('status') == TaskStatus.COMPLETED:
                        task_info['status'] = TaskStatus.COMPLETED
                        task_info['completed_at'] = task_info.get('completed_at', get_current_timestamp())
                    elif result.get('status') == TaskStatus.FAILED:
                        task_info['status'] = TaskStatus.FAILED
                        task_info['error_message'] = result.get('error_message', 'Task failed')
                        task_info['completed_at'] = task_info.get('completed_at', get_current_timestamp())

    def submit_task(self, task_data: Dict[str, Any],
                    task_name: Optional[str] = None) -> Dict[str, Any]:
        from ..parallel.tasks import run_full_pipeline

        task_id = task_data.get('task_id', generate_task_id())

        task_info = {
            'task_id': task_id,
            'name': task_name or f"Calculation_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
            'status': TaskStatus.PENDING,
            'created_at': get_current_timestamp(),
            'updated_at': get_current_timestamp(),
            'task_data': task_data,
            'result': None,
            'error_message': None
        }

        if HAS_CELERY:
            try:
                async_result = run_full_pipeline.delay(task_data)
                task_info['celery_task_id'] = async_result.id
            except Exception as e:
                task_info['status'] = TaskStatus.FAILED
                task_info['error_message'] = f"Failed to submit to Celery: {str(e)}"
                task_info['completed_at'] = get_current_timestamp()
                self._tasks[task_id] = task_info
                return {
                    'task_id': task_id,
                    'status': TaskStatus.FAILED,
                    'error_message': task_info['error_message'],
                    'created_at': task_info['created_at']
                }
        else:
            try:
                task_info['status'] = TaskStatus.RUNNING
                result = run_full_pipeline(task_data)
                task_info['result'] = result
                if isinstance(result, dict) and result.get('status') == TaskStatus.COMPLETED:
                    task_info['status'] = TaskStatus.COMPLETED
                else:
                    task_info['status'] = TaskStatus.FAILED
                    task_info['error_message'] = result.get('error_message', 'Task failed')
                task_info['completed_at'] = get_current_timestamp()
            except Exception as e:
                task_info['status'] = TaskStatus.FAILED
                task_info['error_message'] = str(e)
                task_info['completed_at'] = get_current_timestamp()

        self._tasks[task_id] = task_info

        return {
            'task_id': task_id,
            'celery_task_id': task_info.get('celery_task_id'),
            'status': task_info['status'],
            'created_at': task_info['created_at']
        }

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        if task_id not in self._tasks:
            return None

        self._update_task_status(task_id)
        task_info = self._tasks[task_id]

        return {
            'task_id': task_info['task_id'],
            'name': task_info['name'],
            'status': task_info['status'],
            'created_at': task_info['created_at'],
            'updated_at': task_info.get('updated_at'),
            'completed_at': task_info.get('completed_at'),
            'error_message': task_info.get('error_message')
        }

    def get_task_result(self, task_id: str) -> Optional[Dict[str, Any]]:
        if task_id not in self._tasks:
            return None

        self._update_task_status(task_id)
        task_info = self._tasks[task_id]

        if task_info['status'] == TaskStatus.COMPLETED:
            return task_info.get('result')
        elif task_info['status'] == TaskStatus.FAILED:
            return {
                'task_id': task_id,
                'status': TaskStatus.FAILED,
                'error_message': task_info.get('error_message')
            }
        else:
            return {
                'task_id': task_id,
                'status': task_info['status'],
                'message': 'Task is still in progress'
            }

    def get_all_tasks(self, status: Optional[TaskStatus] = None,
                      limit: int = 100) -> List[Dict[str, Any]]:
        tasks = []
        for task_id, task_info in sorted(
            self._tasks.items(),
            key=lambda x: x[1]['created_at'],
            reverse=True
        ):
            if status is None or task_info['status'] == status:
                tasks.append({
                    'task_id': task_id,
                    'name': task_info['name'],
                    'status': task_info['status'],
                    'created_at': task_info['created_at'],
                    'updated_at': task_info.get('updated_at'),
                    'completed_at': task_info.get('completed_at'),
                })
                if len(tasks) >= limit:
                    break

        return tasks

    def cancel_task(self, task_id: str) -> bool:
        if task_id not in self._tasks:
            return False

        task_info = self._tasks[task_id]
        celery_task_id = task_info.get('celery_task_id')

        if celery_task_id:
            try:
                celery_app.control.revoke(celery_task_id, terminate=True)
                task_info['status'] = TaskStatus.FAILED
                task_info['error_message'] = 'Task cancelled by user'
                task_info['completed_at'] = get_current_timestamp()
                return True
            except Exception as e:
                print(f"Error cancelling task {task_id}: {e}")
                return False

        return False

    def retry_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        if task_id not in self._tasks:
            return None

        task_info = self._tasks[task_id]
        if task_info['status'] != TaskStatus.FAILED:
            return None

        return self.submit_task(
            task_info['task_data'],
            task_name=f"{task_info['name']}_retry"
        )

    def register_task_callback(self, task_id: str, callback: Callable):
        self._task_callbacks[task_id].append(callback)

    def register_status_callback(self, callback: Callable):
        self._status_callbacks.append(callback)

    def _trigger_callbacks(self, task_id: str, result: Any, error: Optional[str] = None):
        for callback in self._task_callbacks.get(task_id, []):
            try:
                callback(task_id, result, error)
            except Exception as e:
                print(f"Callback error for task {task_id}: {e}")

    def _trigger_status_callbacks(self, task_id: str, status: TaskStatus):
        for callback in self._status_callbacks:
            try:
                callback(task_id, status)
            except Exception as e:
                print(f"Status callback error for task {task_id}: {e}")

    def get_task_statistics(self) -> Dict[str, Any]:
        stats = defaultdict(int)
        for task_info in self._tasks.values():
            stats[task_info['status']] += 1

        return {
            'total': len(self._tasks),
            'pending': stats[TaskStatus.PENDING],
            'running': stats[TaskStatus.RUNNING],
            'completed': stats[TaskStatus.COMPLETED],
            'failed': stats[TaskStatus.FAILED]
        }

    def cleanup_old_tasks(self, max_age_hours: int = 24):
        from datetime import datetime, timedelta

        cutoff = datetime.now() - timedelta(hours=max_age_hours)
        tasks_to_remove = []

        for task_id, task_info in self._tasks.items():
            created_at = datetime.fromisoformat(task_info['created_at'].replace('Z', '+00:00'))
            if created_at < cutoff:
                tasks_to_remove.append(task_id)

        for task_id in tasks_to_remove:
            del self._tasks[task_id]

        return len(tasks_to_remove)

    def wait_for_task(self, task_id: str, timeout: Optional[float] = None,
                      poll_interval: float = 2.0) -> Optional[Dict[str, Any]]:
        start_time = time.time()

        while True:
            if timeout is not None and (time.time() - start_time) > timeout:
                return None

            status = self.get_task_status(task_id)
            if status and status['status'] in [TaskStatus.COMPLETED, TaskStatus.FAILED]:
                return self.get_task_result(task_id)

            time.sleep(poll_interval)
