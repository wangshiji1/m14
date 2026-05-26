from .settings import Settings

try:
    from .celery_config import celery_app
    __all__ = ['celery_app', 'Settings']
except ImportError:
    celery_app = None
    __all__ = ['Settings']
