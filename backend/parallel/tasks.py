import traceback
from typing import Dict, List, Any, Optional

try:
    from celery import group, chord, chain
    from config import celery_app
    HAS_CELERY = True
except ImportError:
    HAS_CELERY = False
    group = None
    chord = None
    chain = None
    celery_app = None

import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import (
    SamplingPoint, DataCleaningConfig, KrigingConfig,
    ContourConfig, CalculationType, TaskStatus, ExportConfig,
    CrossSectionConfig, ErrorAnalysisConfig,
)
from ..preprocessing.data_preprocessor import DataPreprocessor
from ..services.stratigraphy import StratumCalculator
from ..services.geotech import GeotechCalculator
from ..export.exporter import ResultExporter
from ..utils.helpers import get_current_timestamp, generate_task_id
from ..algorithms.cross_section import CrossSectionAnalyzer
from ..algorithms.error_analysis import ErrorAnalyzer


def _preprocess_data_impl(points_data: List[Dict[str, Any]],
                          cleaning_config_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        task_id = generate_task_id()
        points = [SamplingPoint(**p) for p in points_data]
        cleaning_config = DataCleaningConfig(**(cleaning_config_dict or {}))
        preprocessor = DataPreprocessor(cleaning_config)

        cleaned_points, stats = preprocessor.process(points)
        cleaned_points_dict = [p.__dict__ for p in cleaned_points]

        return {
            'task_id': task_id,
            'status': TaskStatus.COMPLETED,
            'cleaned_points': cleaned_points_dict,
            'statistics': stats,
            'started_at': get_current_timestamp(),
            'completed_at': get_current_timestamp()
        }
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


def _calculate_kriging_impl(cleaned_points_data: List[Dict[str, Any]],
                            kriging_config_dict: Optional[Dict[str, Any]] = None,
                            calculation_type: str = 'both',
                            strata_names: Optional[List[str]] = None,
                            param_names: Optional[List[str]] = None) -> Dict[str, Any]:
    try:
        task_id = generate_task_id()
        points = [SamplingPoint(**p) for p in cleaned_points_data]
        kriging_config = KrigingConfig(**(kriging_config_dict or {}))

        result = {
            'task_id': task_id,
            'thickness_grids': {},
            'geotech_grids': {}
        }

        calc_type = CalculationType(calculation_type)
        stratum_calc = StratumCalculator(kriging_config=kriging_config)
        geotech_calc = GeotechCalculator(kriging_config=kriging_config)

        if calc_type in [CalculationType.STRATUM_THICKNESS, CalculationType.BOTH]:
            result['thickness_grids'] = stratum_calc.calculate_thickness(points, strata_names)

        if calc_type in [CalculationType.GEOTECH_PARAMS, CalculationType.BOTH]:
            result['geotech_grids'] = geotech_calc.calculate_params(points, param_names, strata_names)

        result['status'] = TaskStatus.COMPLETED
        result['completed_at'] = get_current_timestamp()
        return result
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


def _calculate_contour_impl(kriging_result: Dict[str, Any],
                            contour_config_dict: Optional[Dict[str, Any]] = None,
                            calculation_type: str = 'both') -> Dict[str, Any]:
    try:
        task_id = generate_task_id()
        contour_config = ContourConfig(**(contour_config_dict or {}))
        calc_type = CalculationType(calculation_type)

        contour_calc = StratumCalculator(contour_config=contour_config).contour_calculator

        result = {
            'task_id': task_id,
            'stratum_contours': {},
            'geotech_contours': {}
        }

        if calc_type in [CalculationType.STRATUM_THICKNESS, CalculationType.BOTH]:
            thickness_grids = kriging_result.get('thickness_grids', {})
            result['stratum_contours'] = contour_calc.calculate_stratum_contours(
                thickness_grids, contour_config
            )

        if calc_type in [CalculationType.GEOTECH_PARAMS, CalculationType.BOTH]:
            geotech_grids = kriging_result.get('geotech_grids', {})
            result['geotech_contours'] = contour_calc.calculate_geotech_contours(
                geotech_grids, contour_config
            )

        result['status'] = TaskStatus.COMPLETED
        result['completed_at'] = get_current_timestamp()
        return result
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


def _export_results_impl(task_result: Dict[str, Any],
                         export_config_dict: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    try:
        task_id = generate_task_id()
        export_config = ExportConfig(**(export_config_dict or {}))
        exporter = ResultExporter(export_config)

        output_files = exporter.export_all(task_result)

        return {
            'task_id': task_id,
            'status': TaskStatus.COMPLETED,
            'output_files': output_files,
            'completed_at': get_current_timestamp()
        }
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


def _calculate_cross_section_impl(
    stratum_thickness_grids: Dict[str, Any],
    cross_section_config_dict: Dict[str, Any],
    geotech_param_grids: Optional[Dict[str, Any]] = None,
    task_id_prefix: str = '',
) -> Dict[str, Any]:
    try:
        task_id = f'{task_id_prefix}_cross_section' if task_id_prefix else generate_task_id()
        config = CrossSectionConfig(**cross_section_config_dict)

        analyzer = CrossSectionAnalyzer()
        result = analyzer.generate_cross_section(
            config=config,
            stratum_thickness_grids=stratum_thickness_grids,
            geotech_param_grids=geotech_param_grids,
            task_id=task_id,
        )

        return {
            'task_id': task_id,
            'status': TaskStatus.COMPLETED,
            'cross_section': analyzer.export_to_dict(result),
            'completed_at': get_current_timestamp()
        }
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


def _analyze_errors_impl(
    cleaned_points_data: List[Dict[str, Any]],
    kriging_result: Dict[str, Any],
    error_config_dict: Optional[Dict[str, Any]] = None,
    kriging_config_dict: Optional[Dict[str, Any]] = None,
    task_id_prefix: str = '',
) -> Dict[str, Any]:
    try:
        task_id = f'{task_id_prefix}_error_analysis' if task_id_prefix else generate_task_id()
        config = ErrorAnalysisConfig(**(error_config_dict or {}))
        kriging_config = KrigingConfig(**(kriging_config_dict or {}))

        analyzer = ErrorAnalyzer(config=config)
        points = [SamplingPoint(**p) for p in cleaned_points_data]

        stratum_thickness_grids = kriging_result.get('thickness_grids', {})

        result = analyzer.analyze(
            points=points,
            kriging_config=kriging_config,
            stratum_thickness_grids=stratum_thickness_grids,
            task_id=task_id,
        )

        per_point_errors = []
        for pe in result.per_point_errors:
            per_point_errors.append({
                'point_id': pe.point_id,
                'estimated_value': pe.estimated_value,
                'actual_value': pe.actual_value,
                'absolute_error': pe.absolute_error,
                'relative_error': pe.relative_error,
                'kriging_variance': pe.kriging_variance,
                'confidence_lower': pe.confidence_lower,
                'confidence_upper': pe.confidence_upper,
                'confidence_level': pe.confidence_level,
            })

        per_stratum_stats = {}
        for stratum, stats in result.per_stratum_statistics.items():
            per_stratum_stats[stratum] = {
                'mean_absolute_error': stats.mean_absolute_error,
                'root_mean_squared_error': stats.root_mean_squared_error,
                'mean_relative_error': stats.mean_relative_error,
                'r_squared': stats.r_squared,
            }

        return {
            'task_id': task_id,
            'status': TaskStatus.COMPLETED,
            'overall_statistics': {
                'mean_absolute_error': result.overall_statistics.mean_absolute_error,
                'root_mean_squared_error': result.overall_statistics.root_mean_squared_error,
                'mean_relative_error': result.overall_statistics.mean_relative_error,
                'r_squared': result.overall_statistics.r_squared,
            },
            'per_stratum_statistics': per_stratum_stats,
            'per_point_errors': per_point_errors,
            'has_uncertainty_grid': result.uncertainty_grid is not None,
            'completed_at': get_current_timestamp()
        }
    except Exception as e:
        return {
            'task_id': 'unknown',
            'status': TaskStatus.FAILED,
            'error_message': str(e),
            'traceback': traceback.format_exc(),
            'completed_at': get_current_timestamp()
        }


if HAS_CELERY:
    @celery_app.task(bind=True, name='backend.parallel.tasks.preprocess_data',
                     queue='preprocessing', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 3, 'countdown': 5})
    def preprocess_data(self, points_data, cleaning_config_dict=None):
        result = _preprocess_data_impl(points_data, cleaning_config_dict)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.calculate_kriging',
                     queue='computing', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 2, 'countdown': 10})
    def calculate_kriging(self, cleaned_points_data, kriging_config_dict=None,
                          calculation_type='both', strata_names=None, param_names=None):
        result = _calculate_kriging_impl(cleaned_points_data, kriging_config_dict,
                                         calculation_type, strata_names, param_names)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.calculate_contour',
                     queue='computing', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 2, 'countdown': 10})
    def calculate_contour(self, kriging_result, contour_config_dict=None, calculation_type='both'):
        result = _calculate_contour_impl(kriging_result, contour_config_dict, calculation_type)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.export_results',
                     queue='export', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 2, 'countdown': 10})
    def export_results(self, task_result, export_config_dict=None):
        result = _export_results_impl(task_result, export_config_dict)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.calculate_cross_section',
                     queue='computing', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 2, 'countdown': 10})
    def calculate_cross_section(self, stratum_thickness_grids, cross_section_config_dict,
                                geotech_param_grids=None, task_id_prefix=''):
        result = _calculate_cross_section_impl(stratum_thickness_grids, cross_section_config_dict,
                                               geotech_param_grids, task_id_prefix)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.analyze_errors',
                     queue='computing', autoretry_for=(Exception,),
                     retry_kwargs={'max_retries': 2, 'countdown': 10})
    def analyze_errors(self, cleaned_points_data, kriging_result, error_config_dict=None,
                       kriging_config_dict=None, task_id_prefix=''):
        result = _analyze_errors_impl(cleaned_points_data, kriging_result, error_config_dict,
                                      kriging_config_dict, task_id_prefix)
        result['task_id'] = getattr(self, 'request', {}).get('id', result['task_id'])
        return result

    @celery_app.task(bind=True, name='backend.parallel.tasks.run_full_pipeline',
                     queue='scheduling')
    def run_full_pipeline(self, task_data):
        pipeline_task_id = task_data.get('task_id', generate_task_id())

        points_data = task_data['points']
        calculation_type = task_data.get('calculation_type', 'both')
        cleaning_config = task_data.get('cleaning_config', {})
        kriging_config = task_data.get('kriging_config', {})
        contour_config = task_data.get('contour_config', {})
        export_config = task_data.get('export_config', {})
        strata_names = task_data.get('strata_names')
        param_names = task_data.get('geotech_param_names')

        preprocess_result = preprocess_data(points_data, cleaning_config)

        if preprocess_result['status'] == TaskStatus.FAILED:
            return {
                'task_id': pipeline_task_id,
                'status': TaskStatus.FAILED,
                'error_message': f"Preprocessing failed: {preprocess_result.get('error_message')}",
                'completed_at': get_current_timestamp()
            }

        cleaned_points = preprocess_result['cleaned_points']

        kriging_result = calculate_kriging(cleaned_points, kriging_config,
                                           calculation_type, strata_names, param_names)

        if kriging_result['status'] == TaskStatus.FAILED:
            return {
                'task_id': pipeline_task_id,
                'status': TaskStatus.FAILED,
                'error_message': f"Kriging failed: {kriging_result.get('error_message')}",
                'completed_at': get_current_timestamp()
            }

        contour_result = calculate_contour(kriging_result, contour_config, calculation_type)

        full_result = {
            **kriging_result,
            **contour_result,
            'cleaned_points': cleaned_points,
            'preprocessing_stats': preprocess_result.get('statistics', {})
        }

        export_result = export_results(full_result, export_config)

        return {
            'task_id': pipeline_task_id,
            'status': TaskStatus.COMPLETED,
            'result': full_result,
            'output_files': export_result.get('output_files', {}),
            'completed_at': get_current_timestamp()
        }
else:
    preprocess_data = _preprocess_data_impl
    calculate_kriging = _calculate_kriging_impl
    calculate_contour = _calculate_contour_impl
    export_results = _export_results_impl
    calculate_cross_section = _calculate_cross_section_impl
    analyze_errors = _analyze_errors_impl

    def run_full_pipeline(task_data):
        pipeline_task_id = task_data.get('task_id', generate_task_id())

        points_data = task_data['points']
        calculation_type = task_data.get('calculation_type', 'both')
        cleaning_config = task_data.get('cleaning_config', {})
        kriging_config = task_data.get('kriging_config', {})
        contour_config = task_data.get('contour_config', {})
        export_config = task_data.get('export_config', {})
        strata_names = task_data.get('strata_names')
        param_names = task_data.get('geotech_param_names')

        preprocess_result = preprocess_data(points_data, cleaning_config)

        if preprocess_result['status'] == TaskStatus.FAILED:
            return {
                'task_id': pipeline_task_id,
                'status': TaskStatus.FAILED,
                'error_message': f"Preprocessing failed: {preprocess_result.get('error_message')}",
                'completed_at': get_current_timestamp()
            }

        cleaned_points = preprocess_result['cleaned_points']

        kriging_result = calculate_kriging(cleaned_points, kriging_config,
                                           calculation_type, strata_names, param_names)

        if kriging_result['status'] == TaskStatus.FAILED:
            return {
                'task_id': pipeline_task_id,
                'status': TaskStatus.FAILED,
                'error_message': f"Kriging failed: {kriging_result.get('error_message')}",
                'completed_at': get_current_timestamp()
            }

        contour_result = calculate_contour(kriging_result, contour_config, calculation_type)

        full_result = {
            **kriging_result,
            **contour_result,
            'cleaned_points': cleaned_points,
            'preprocessing_stats': preprocess_result.get('statistics', {})
        }

        export_result = export_results(full_result, export_config)

        return {
            'task_id': pipeline_task_id,
            'status': TaskStatus.COMPLETED,
            'result': full_result,
            'output_files': export_result.get('output_files', {}),
            'completed_at': get_current_timestamp()
        }