import os
import json
import traceback
from flask import Flask, request, jsonify, send_file, render_template
from flask_cors import CORS
from typing import List, Dict, Any, Optional
import warnings
warnings.filterwarnings('ignore')

from config.settings import Settings
from backend.models.schemas import (
    SamplingPoint, DataCleaningConfig, KrigingConfig,
    ContourConfig, CalculationType, TaskStatus, ExportConfig, ExportFormat,
    CrossSectionConfig, ErrorAnalysisConfig, CalculationTemplate
)
from backend.preprocessing.data_preprocessor import DataPreprocessor
from backend.scheduler.scheduler import TaskScheduler
from backend.utils.helpers import generate_task_id, points_to_geojson, get_current_timestamp
from backend.utils.helpers import ensure_directory
from backend.algorithms.cross_section import CrossSectionAnalyzer
from backend.algorithms.error_analysis import ErrorAnalyzer
from backend.algorithms.template_manager import TemplateManager


def create_app() -> Flask:
    app = Flask(__name__,
                template_folder='../frontend/templates',
                static_folder='../frontend/static')

    CORS(app)

    app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024
    ensure_directory(Settings.DATA_INPUT_DIR)
    ensure_directory(Settings.DATA_OUTPUT_DIR)

    scheduler = TaskScheduler()
    preprocessor = DataPreprocessor()
    cross_section_analyzer = CrossSectionAnalyzer()
    error_analyzer = ErrorAnalyzer()
    template_manager = TemplateManager()

    @app.route('/')
    def index():
        return render_template('index.html')

    @app.route('/api/health', methods=['GET'])
    def health_check():
        return jsonify({
            'status': 'healthy',
            'service': 'geological-computing-platform',
            'timestamp': get_current_timestamp()
        })

    @app.route('/api/tasks/stats', methods=['GET'])
    def get_task_statistics():
        stats = scheduler.get_task_statistics()
        return jsonify(stats)

    @app.route('/api/tasks', methods=['GET'])
    def get_tasks():
        status = request.args.get('status')
        limit = int(request.args.get('limit', 100))

        if status:
            try:
                status_enum = TaskStatus(status)
            except ValueError:
                return jsonify({'error': 'Invalid status'}), 400
        else:
            status_enum = None

        tasks = scheduler.get_all_tasks(status=status_enum, limit=limit)
        return jsonify({'tasks': tasks})

    @app.route('/api/tasks/<task_id>', methods=['GET'])
    def get_task(task_id: str):
        result = scheduler.get_task_result(task_id)
        if result is None:
            return jsonify({'error': 'Task not found'}), 404
        return jsonify(result)

    @app.route('/api/tasks/<task_id>/status', methods=['GET'])
    def get_task_status(task_id: str):
        status = scheduler.get_task_status(task_id)
        if status is None:
            return jsonify({'error': 'Task not found'}), 404
        return jsonify(status)

    @app.route('/api/tasks/<task_id>/cancel', methods=['POST'])
    def cancel_task(task_id: str):
        success = scheduler.cancel_task(task_id)
        if not success:
            return jsonify({'error': 'Task not found or cannot be cancelled'}), 404
        return jsonify({'success': True, 'message': 'Task cancelled'})

    @app.route('/api/tasks/<task_id>/retry', methods=['POST'])
    def retry_task(task_id: str):
        result = scheduler.retry_task(task_id)
        if result is None:
            return jsonify({'error': 'Task not found or not failed'}), 404
        return jsonify(result)

    @app.route('/api/calculate', methods=['POST'])
    def submit_calculation():
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400

            points_data = data.get('points', [])
            if not points_data:
                return jsonify({'error': 'No sampling points provided'}), 400

            task_name = data.get('name', 'Unnamed Calculation')
            calculation_type = data.get('calculation_type', CalculationType.BOTH)

            try:
                calc_type = CalculationType(calculation_type)
            except ValueError:
                return jsonify({'error': 'Invalid calculation type'}), 400

            cleaning_config_dict = data.get('cleaning_config', {})
            kriging_config_dict = data.get('kriging_config', {})
            contour_config_dict = data.get('contour_config', {})
            export_config_dict = data.get('export_config', {})
            strata_names = data.get('strata_names')
            param_names = data.get('geotech_param_names')

            task_id = generate_task_id()

            task_data = {
                'task_id': task_id,
                'points': points_data,
                'calculation_type': calc_type.value,
                'cleaning_config': cleaning_config_dict,
                'kriging_config': kriging_config_dict,
                'contour_config': contour_config_dict,
                'export_config': export_config_dict,
                'strata_names': strata_names,
                'geotech_param_names': param_names
            }

            result = scheduler.submit_task(task_data, task_name)
            return jsonify(result), 202

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/data/upload', methods=['POST'])
    def upload_data():
        try:
            if 'file' not in request.files:
                return jsonify({'error': 'No file provided'}), 400

            file = request.files['file']
            if file.filename == '':
                return jsonify({'error': 'No file selected'}), 400

            filename = file.filename
            filepath = os.path.join(Settings.DATA_INPUT_DIR, filename)
            file.save(filepath)

            points = preprocessor.load_from_file(filepath)

            points_dict = [p.__dict__ for p in points]

            return jsonify({
                'success': True,
                'filename': filename,
                'num_points': len(points),
                'points': points_dict
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/data/preview', methods=['POST'])
    def preview_data():
        try:
            data = request.get_json()
            points_data = data.get('points', [])

            if not points_data:
                return jsonify({'error': 'No points provided'}), 400

            points = [SamplingPoint(**p) for p in points_data]
            cleaning_config_dict = data.get('cleaning_config', {})
            cleaning_config = DataCleaningConfig(**cleaning_config_dict)

            preview_preprocessor = DataPreprocessor(cleaning_config)
            cleaned_points, stats = preview_preprocessor.process(points)

            cleaned_points_dict = [p.__dict__ for p in cleaned_points]
            geojson = points_to_geojson(cleaned_points)

            return jsonify({
                'success': True,
                'original_count': len(points),
                'cleaned_count': len(cleaned_points),
                'statistics': stats,
                'cleaned_points': cleaned_points_dict,
                'geojson': geojson
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/data/template', methods=['GET'])
    def get_template():
        try:
            template_path = preprocessor.save_sample_template(Settings.DATA_INPUT_DIR)
            return send_file(
                template_path,
                as_attachment=True,
                download_name='sampling_points_template.csv'
            )
        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/tasks/<task_id>/download/<file_type>', methods=['GET'])
    def download_result(task_id: str, file_type: str):
        try:
            result = scheduler.get_task_result(task_id)
            if result is None or result.get('status') != TaskStatus.COMPLETED:
                return jsonify({'error': 'Task not completed or not found'}), 404

            output_files = result.get('output_files', {})

            file_paths = []
            for key, path in output_files.items():
                if file_type in key and os.path.exists(path):
                    file_paths.append(path)

            if not file_paths:
                return jsonify({'error': f'No files found for type: {file_type}'}), 404

            if len(file_paths) == 1:
                return send_file(file_paths[0], as_attachment=True)
            else:
                import zipfile
                import io
                zip_buffer = io.BytesIO()
                with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                    for path in file_paths:
                        zip_file.write(path, os.path.basename(path))
                zip_buffer.seek(0)
                return send_file(
                    zip_buffer,
                    as_attachment=True,
                    download_name=f'{task_id}_{file_type}.zip'
                )

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/tasks/<task_id>/files', methods=['GET'])
    def get_output_files(task_id: str):
        try:
            result = scheduler.get_task_result(task_id)
            if result is None:
                return jsonify({'error': 'Task not found'}), 404

            output_files = result.get('output_files', {})
            file_list = []
            for key, path in output_files.items():
                if os.path.exists(path):
                    file_list.append({
                        'key': key,
                        'filename': os.path.basename(path),
                        'size': os.path.getsize(path),
                        'path': path
                    })

            return jsonify({
                'task_id': task_id,
                'files': file_list
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/config/defaults', methods=['GET'])
    def get_default_config():
        return jsonify({
            'cleaning_config': DataCleaningConfig().__dict__,
            'kriging_config': KrigingConfig().__dict__,
            'contour_config': ContourConfig().__dict__,
            'error_analysis_config': ErrorAnalysisConfig().__dict__,
            'cross_section_config': {
                'resolution': 50,
                'max_depth': 50.0,
                'depth_interval': 1.0,
                'include_geotech': True,
                'smooth_profile': True,
                'smooth_sigma': 1.0,
            },
            'export_config': {
                'format': ExportConfig().format.value,
                'include_grid_data': ExportConfig().include_grid_data,
                'include_contour_data': ExportConfig().include_contour_data,
                'include_raw_points': ExportConfig().include_raw_points,
                'crs': ExportConfig().crs
            },
            'calculation_types': [e.value for e in CalculationType],
            'export_formats': [e.value for e in ExportFormat]
        })

    @app.route('/api/cross-section', methods=['POST'])
    def generate_cross_section():
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400

            task_id = data.get('task_id')
            if not task_id:
                return jsonify({'error': 'task_id is required'}), 400

            result = scheduler.get_task_result(task_id)
            if not result:
                return jsonify({'error': 'Task not found'}), 404

            if result.get('status') != TaskStatus.COMPLETED:
                return jsonify({'error': 'Task not completed'}), 400

            config_dict = data.get('config', {})
            if 'start_point' not in config_dict or 'end_point' not in config_dict:
                return jsonify({'error': 'start_point and end_point are required'}), 400

            config = CrossSectionConfig(**config_dict)

            stratum_thickness_grids = result.get('stratum_thickness_grids', {})
            geotech_param_grids = result.get('geotech_param_grids', {})

            if not stratum_thickness_grids:
                return jsonify({'error': 'No stratum thickness data available'}), 400

            cs_result = cross_section_analyzer.generate_cross_section(
                config=config,
                stratum_thickness_grids=stratum_thickness_grids,
                geotech_param_grids=geotech_param_grids,
                task_id=f'{task_id}_cross_section',
            )

            return jsonify(cross_section_analyzer.export_to_dict(cs_result))

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/error-analysis', methods=['POST'])
    def analyze_errors():
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400

            task_id = data.get('task_id')
            if not task_id:
                return jsonify({'error': 'task_id is required'}), 400

            result = scheduler.get_task_result(task_id)
            if not result:
                return jsonify({'error': 'Task not found'}), 404

            if result.get('status') != TaskStatus.COMPLETED:
                return jsonify({'error': 'Task not completed'}), 400

            config_dict = data.get('config', {})
            config = ErrorAnalysisConfig(**config_dict)
            error_analyzer.config = config

            points_data = result.get('cleaned_points', [])
            points = [SamplingPoint(**p) for p in points_data]

            kriging_config_dict = data.get('kriging_config', KrigingConfig().__dict__)
            kriging_config = KrigingConfig(**kriging_config_dict)

            stratum_thickness_grids = result.get('stratum_thickness_grids', {})

            error_result = error_analyzer.analyze(
                points=points,
                kriging_config=kriging_config,
                stratum_thickness_grids=stratum_thickness_grids,
                task_id=f'{task_id}_error_analysis',
            )

            per_point_errors = []
            for pe in error_result.per_point_errors:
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
            for stratum, stats in error_result.per_stratum_statistics.items():
                per_stratum_stats[stratum] = {
                    'mean_absolute_error': stats.mean_absolute_error,
                    'root_mean_squared_error': stats.root_mean_squared_error,
                    'mean_relative_error': stats.mean_relative_error,
                    'r_squared': stats.r_squared,
                }

            return jsonify({
                'task_id': error_result.task_id,
                'overall_statistics': {
                    'mean_absolute_error': error_result.overall_statistics.mean_absolute_error,
                    'root_mean_squared_error': error_result.overall_statistics.root_mean_squared_error,
                    'mean_relative_error': error_result.overall_statistics.mean_relative_error,
                    'r_squared': error_result.overall_statistics.r_squared,
                },
                'per_stratum_statistics': per_stratum_stats,
                'per_point_errors': per_point_errors,
                'has_uncertainty_grid': error_result.uncertainty_grid is not None,
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates', methods=['GET'])
    def list_templates():
        try:
            tag = request.args.get('tag')
            search = request.args.get('search')

            templates = template_manager.list_templates(tag=tag, search_term=search)

            templates_list = []
            for tpl in templates:
                templates_list.append({
                    'template_id': tpl.template_id,
                    'name': tpl.name,
                    'description': tpl.description,
                    'created_at': tpl.created_at,
                    'updated_at': tpl.updated_at,
                    'tags': tpl.tags,
                    'usage_count': tpl.usage_count,
                })

            return jsonify({'templates': templates_list})

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates/<template_id>', methods=['GET'])
    def get_template_detail(template_id: str):
        try:
            template = template_manager.get_template(template_id)
            if not template:
                return jsonify({'error': 'Template not found'}), 404

            return jsonify({
                'template_id': template.template_id,
                'name': template.name,
                'description': template.description,
                'created_at': template.created_at,
                'updated_at': template.updated_at,
                'cleaning_config': template.cleaning_config.__dict__,
                'kriging_config': template.kriging_config.__dict__,
                'contour_config': template.contour_config.__dict__,
                'error_config': template.error_config.__dict__ if template.error_config else None,
                'default_strata': template.default_strata,
                'default_geotech_params': template.default_geotech_params,
                'tags': template.tags,
                'usage_count': template.usage_count,
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates', methods=['POST'])
    def create_template():
        try:
            data = request.get_json()
            if not data:
                return jsonify({'error': 'No data provided'}), 400

            name = data.get('name')
            if not name:
                return jsonify({'error': 'Template name is required'}), 400

            cleaning_config = DataCleaningConfig(**data.get('cleaning_config', {}))
            kriging_config = KrigingConfig(**data.get('kriging_config', {}))
            contour_config = ContourConfig(**data.get('contour_config', {}))
            error_config = ErrorAnalysisConfig(**data.get('error_config', {})) if data.get('error_config') else None

            template = template_manager.create_template(
                name=name,
                cleaning_config=cleaning_config,
                kriging_config=kriging_config,
                contour_config=contour_config,
                error_config=error_config,
                description=data.get('description'),
                default_strata=data.get('default_strata', []),
                default_geotech_params=data.get('default_geotech_params', []),
                tags=data.get('tags', []),
            )

            return jsonify({
                'template_id': template.template_id,
                'name': template.name,
                'created_at': template.created_at,
            }), 201

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates/<template_id>', methods=['PUT'])
    def update_template(template_id: str):
        try:
            data = request.get_json() or {}

            cleaning_config = DataCleaningConfig(**data.get('cleaning_config', {})) if data.get('cleaning_config') else None
            kriging_config = KrigingConfig(**data.get('kriging_config', {})) if data.get('kriging_config') else None
            contour_config = ContourConfig(**data.get('contour_config', {})) if data.get('contour_config') else None
            error_config = ErrorAnalysisConfig(**data.get('error_config', {})) if data.get('error_config') else None

            template = template_manager.update_template(
                template_id=template_id,
                name=data.get('name'),
                cleaning_config=cleaning_config,
                kriging_config=kriging_config,
                contour_config=contour_config,
                error_config=error_config,
                description=data.get('description'),
                default_strata=data.get('default_strata'),
                default_geotech_params=data.get('default_geotech_params'),
                tags=data.get('tags'),
            )

            if not template:
                return jsonify({'error': 'Template not found'}), 404

            return jsonify({
                'template_id': template.template_id,
                'name': template.name,
                'updated_at': template.updated_at,
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates/<template_id>', methods=['DELETE'])
    def delete_template(template_id: str):
        try:
            success = template_manager.delete_template(template_id)
            if not success:
                return jsonify({'error': 'Template not found'}), 404

            return jsonify({'success': True, 'message': 'Template deleted'})

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.route('/api/templates/<template_id>/apply', methods=['POST'])
    def apply_template(template_id: str):
        try:
            config = template_manager.apply_template(template_id)
            if not config:
                return jsonify({'error': 'Template not found'}), 404

            return jsonify({
                'cleaning_config': config['cleaning_config'].__dict__,
                'kriging_config': config['kriging_config'].__dict__,
                'contour_config': config['contour_config'].__dict__,
                'error_config': config['error_config'].__dict__ if config['error_config'] else None,
                'default_strata': config['default_strata'],
                'default_geotech_params': config['default_geotech_params'],
            })

        except Exception as e:
            return jsonify({
                'error': str(e),
                'traceback': traceback.format_exc()
            }), 500

    @app.errorhandler(404)
    def not_found(error):
        return jsonify({'error': 'Not found'}), 404

    @app.errorhandler(500)
    def internal_error(error):
        return jsonify({'error': 'Internal server error'}), 500

    return app


app = create_app()


if __name__ == '__main__':
    from backend.utils.helpers import get_current_timestamp
    app.run(
        host=Settings.FLASK_HOST,
        port=Settings.FLASK_PORT,
        debug=True
    )
