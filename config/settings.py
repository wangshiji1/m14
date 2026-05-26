import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class Settings:
    REDIS_URL = os.getenv('REDIS_URL', 'redis://localhost:6379/0')
    CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')
    CELERY_RESULT_BACKEND = os.getenv('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')
    FLASK_HOST = os.getenv('FLASK_HOST', '0.0.0.0')
    FLASK_PORT = int(os.getenv('FLASK_PORT', '5000'))
    DATA_INPUT_DIR = os.path.abspath(os.getenv('DATA_INPUT_DIR', './data/input'))
    DATA_OUTPUT_DIR = os.path.abspath(os.getenv('DATA_OUTPUT_DIR', './data/output'))

    CELERY_TASK_SERIALIZER = 'json'
    CELERY_RESULT_SERIALIZER = 'json'
    CELERY_ACCEPT_CONTENT = ['json']
    CELERY_TIMEZONE = 'Asia/Shanghai'
    CELERY_ENABLE_UTC = True
    CELERY_TASK_RESULT_EXPIRES = 3600 * 24
    CELERYD_PREFETCH_MULTIPLIER = 1
    CELERYD_MAX_TASKS_PER_CHILD = 1000

    KRIGING_DEFAULT_VARIOMODEL = 'spherical'
    KRIGING_DEFAULT_NLAGS = 6
    KRIGING_DEFAULT_ENABLE_DISTANCE = False

    CONTOUR_LEVELS_DEFAULT = 10
    CONTOUR_SMOOTHING = 0.5

    OUTPUT_GEOJSON_CRS = 'EPSG:4326'
    OUTPUT_SHAPEFILE_CRS = 'EPSG:4326'
