from celery import Celery
from .settings import Settings

celery_app = Celery('geological_computing')

celery_app.conf.update(
    broker_url=Settings.CELERY_BROKER_URL,
    result_backend=Settings.CELERY_RESULT_BACKEND,
    task_serializer=Settings.CELERY_TASK_SERIALIZER,
    result_serializer=Settings.CELERY_RESULT_SERIALIZER,
    accept_content=Settings.CELERY_ACCEPT_CONTENT,
    timezone=Settings.CELERY_TIMEZONE,
    enable_utc=Settings.CELERY_ENABLE_UTC,
    task_result_expires=Settings.CELERY_TASK_RESULT_EXPIRES,
    worker_prefetch_multiplier=Settings.CELERYD_PREFETCH_MULTIPLIER,
    worker_max_tasks_per_child=Settings.CELERYD_MAX_TASKS_PER_CHILD,
    task_routes={
        'backend.parallel.tasks.preprocess_data': {'queue': 'preprocessing'},
        'backend.parallel.tasks.calculate_kriging': {'queue': 'computing'},
        'backend.parallel.tasks.calculate_contour': {'queue': 'computing'},
        'backend.parallel.tasks.calculate_stratum_thickness': {'queue': 'computing'},
        'backend.parallel.tasks.calculate_geotech_params': {'queue': 'computing'},
        'backend.parallel.tasks.export_results': {'queue': 'export'},
        'backend.parallel.tasks.run_full_pipeline': {'queue': 'scheduling'},
    }
)

celery_app.autodiscover_tasks(['backend.parallel'])
