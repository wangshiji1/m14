import os
import pandas as pd
import numpy as np
from typing import List, Dict, Optional, Tuple, Any
from collections import defaultdict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import SamplingPoint, DataCleaningConfig
from ..algorithms.data_cleaning import DataCleaner
from ..utils.helpers import ensure_directory


class DataPreprocessor:
    def __init__(self, cleaning_config: Optional[DataCleaningConfig] = None):
        self.cleaning_config = cleaning_config or DataCleaningConfig()
        self.cleaner = DataCleaner(self.cleaning_config)

    def load_from_file(self, file_path: str,
                       file_type: Optional[str] = None) -> List[SamplingPoint]:
        file_path = os.path.abspath(file_path)
        if not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        if file_type is None:
            file_type = os.path.splitext(file_path)[1].lower().lstrip('.')

        if file_type in ['csv', 'txt']:
            return self._load_from_csv(file_path)
        elif file_type in ['xlsx', 'xls']:
            return self._load_from_excel(file_path)
        elif file_type == 'json':
            return self._load_from_json(file_path)
        else:
            raise ValueError(f"Unsupported file type: {file_type}")

    def _load_from_csv(self, file_path: str) -> List[SamplingPoint]:
        df = pd.read_csv(file_path)
        return self._dataframe_to_points(df)

    def _load_from_excel(self, file_path: str) -> List[SamplingPoint]:
        df = pd.read_excel(file_path)
        return self._dataframe_to_points(df)

    def _load_from_json(self, file_path: str) -> List[SamplingPoint]:
        import json
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return self._dict_to_points(data)

    def _dataframe_to_points(self, df: pd.DataFrame) -> List[SamplingPoint]:
        points = []

        column_mapping = self._detect_columns(df.columns)

        for idx, row in df.iterrows():
            point_id = str(row.get(column_mapping['id'], f'point_{idx}'))

            x_col = column_mapping['x']
            y_col = column_mapping['y']
            if x_col is None or y_col is None:
                continue

            x = float(row[x_col])
            y = float(row[y_col])
            z = float(row[column_mapping['z']]) if column_mapping['z'] in df.columns and pd.notna(row[column_mapping['z']]) else None

            stratum = str(row[column_mapping['stratum']]) if column_mapping['stratum'] in df.columns and pd.notna(row[column_mapping['stratum']]) else None
            thickness = float(row[column_mapping['thickness']]) if column_mapping['thickness'] in df.columns and pd.notna(row[column_mapping['thickness']]) else None

            geotech_params = {}
            for param_col in column_mapping['geotech_params']:
                if param_col in df.columns and pd.notna(row[param_col]):
                    try:
                        geotech_params[param_col] = float(row[param_col])
                    except (ValueError, TypeError):
                        pass

            attributes = {}
            known_columns = set(column_mapping.values())
            known_columns.discard(None)
            for col in df.columns:
                if col not in known_columns and pd.notna(row[col]):
                    attributes[col] = row[col]

            point = SamplingPoint(
                id=point_id,
                x=x,
                y=y,
                z=z,
                stratum=stratum,
                thickness=thickness,
                geotech_params=geotech_params,
                attributes=attributes
            )
            points.append(point)

        return points

    def _detect_columns(self, columns: List[str]) -> Dict[str, Any]:
        def find_match(patterns, cols):
            for pat in patterns:
                for col in cols:
                    if pat.lower() in str(col).lower():
                        return col
            return None

        mapping = {
            'id': find_match(['id', '编号', '点号', 'point_id'], columns),
            'x': find_match(['x', 'lon', '经度', 'x坐标'], columns),
            'y': find_match(['y', 'lat', '纬度', 'y坐标'], columns),
            'z': find_match(['z', 'elevation', '高程', '标高'], columns),
            'stratum': find_match(['stratum', '地层', '层位', '岩层', '土壤类型'], columns),
            'thickness': find_match(['thickness', '厚度', '层厚'], columns),
            'geotech_params': []
        }

        geotech_patterns = [
            'bearing_capacity', '承载力',
            'modulus', '模量', '弹性模量', '压缩模量',
            'cohesion', '粘聚力', 'c值',
            'friction', '内摩擦角', 'φ值', 'phi',
            'permeability', '渗透系数',
            'density', '密度', '重度',
            'water_content', '含水率', '含水量',
            'porosity', '孔隙比', '孔隙度',
            'liquid_limit', '液限',
            'plastic_limit', '塑限',
            'plasticity_index', '塑性指数',
            'compression_coefficient', '压缩系数',
            'spt_n', 'n值', '标贯',
            'cpt_qc', '锥尖阻力', 'qc',
            'cpt_fs', '侧壁摩阻力', 'fs'
        ]

        known_prefixes = ['id', 'x', 'y', 'z', 'lon', 'lat', 'stratum', 'thickness', '高程', '坐标', '编号', '点号']

        for col in columns:
            col_lower = str(col).lower()
            is_known = False
            for prefix in known_prefixes:
                if prefix.lower() in col_lower:
                    is_known = True
                    break

            if not is_known:
                try:
                    float_col = str(col)
                    if any(p.lower() in col_lower for p in geotech_patterns):
                        mapping['geotech_params'].append(col)
                    elif not any(k in col_lower for k in ['name', 'remark', 'note', '注释', '备注', '日期', '时间', 'date', 'time']):
                        mapping['geotech_params'].append(col)
                except:
                    pass

        return mapping

    def _dict_to_points(self, data: Any) -> List[SamplingPoint]:
        points = []

        if isinstance(data, list):
            items = data
        elif isinstance(data, dict) and 'features' in data:
            items = data['features']
        elif isinstance(data, dict):
            items = [data]
        else:
            raise ValueError("Invalid JSON format")

        for idx, item in enumerate(items):
            if 'geometry' in item and 'properties' in item:
                coords = item['geometry'].get('coordinates', [])
                props = item.get('properties', {})
                point_id = str(props.get('id', f'point_{idx}'))
                x = float(coords[0]) if len(coords) > 0 else 0.0
                y = float(coords[1]) if len(coords) > 1 else 0.0
                z = float(coords[2]) if len(coords) > 2 else None

                stratum = props.get('stratum') or props.get('地层')
                thickness = props.get('thickness') or props.get('厚度')
                if thickness is not None:
                    thickness = float(thickness)

                geotech_params = {}
                for k, v in props.items():
                    if k not in ['id', 'stratum', 'thickness', '地层', '厚度']:
                        try:
                            geotech_params[k] = float(v)
                        except (ValueError, TypeError):
                            pass

                point = SamplingPoint(
                    id=point_id,
                    x=x,
                    y=y,
                    z=z,
                    stratum=stratum,
                    thickness=thickness,
                    geotech_params=geotech_params,
                    attributes=props
                )
            else:
                point_id = str(item.get('id', f'point_{idx}'))
                x = float(item.get('x', item.get('lon', 0.0)))
                y = float(item.get('y', item.get('lat', 0.0)))
                z = item.get('z')
                if z is not None:
                    z = float(z)

                stratum = item.get('stratum')
                thickness = item.get('thickness')
                if thickness is not None:
                    thickness = float(thickness)

                geotech_params = item.get('geotech_params', {})
                attributes = {k: v for k, v in item.items()
                              if k not in ['id', 'x', 'y', 'z', 'stratum', 'thickness', 'geotech_params']}

                point = SamplingPoint(
                    id=point_id,
                    x=x,
                    y=y,
                    z=z,
                    stratum=stratum,
                    thickness=thickness,
                    geotech_params=geotech_params,
                    attributes=attributes
                )

            points.append(point)

        return points

    def process(self, points: List[SamplingPoint]) -> Tuple[List[SamplingPoint], Dict[str, Any]]:
        cleaned_points, cleaning_stats = self.cleaner.clean(points)
        data_stats = self.cleaner.get_data_statistics(cleaned_points)

        stats = {
            'cleaning': cleaning_stats,
            'data': data_stats
        }

        return cleaned_points, stats

    def save_sample_template(self, output_dir: str) -> str:
        output_dir = ensure_directory(output_dir)
        template_path = os.path.join(output_dir, 'sampling_points_template.csv')

        template_data = {
            'id': ['BH001', 'BH002', 'BH003', 'BH004', 'BH005'],
            'x': [116.397, 116.398, 116.399, 116.400, 116.401],
            'y': [39.908, 39.909, 39.910, 39.911, 39.912],
            'z': [45.2, 44.8, 46.1, 45.5, 44.9],
            'stratum': ['粉质黏土', '粉质黏土', '粉土', '粉土', '粉质黏土'],
            'thickness': [2.5, 3.2, 1.8, 2.1, 2.8],
            '承载力_kPa': [180, 160, 200, 190, 170],
            '压缩模量_MPa': [12.5, 10.2, 15.8, 14.1, 11.6],
            '内摩擦角_°': [18.5, 17.2, 22.3, 21.0, 19.1],
            '粘聚力_kPa': [35, 28, 22, 25, 30]
        }

        df = pd.DataFrame(template_data)
        df.to_csv(template_path, index=False, encoding='utf-8-sig')

        return template_path
