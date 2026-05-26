import os
import json
import numpy as np
import pandas as pd
from typing import Dict, List, Any, Optional
from datetime import datetime
from collections import OrderedDict
import warnings
warnings.filterwarnings('ignore')

from ..models.schemas import ExportConfig, ExportFormat, SamplingPoint
from ..utils.helpers import ensure_directory, points_to_geojson
from config.settings import Settings


class ResultExporter:
    def __init__(self, config: Optional[ExportConfig] = None):
        self.config = config or ExportConfig()

    def export_all(self, result_data: Dict[str, Any]) -> Dict[str, str]:
        output_dir = self.config.output_dir or Settings.DATA_OUTPUT_DIR
        output_dir = ensure_directory(output_dir)

        task_id = result_data.get('task_id', 'unknown')
        prefix = f"{self.config.filename_prefix}_{task_id}"

        output_files = {}

        if self.config.include_raw_points and 'cleaned_points' in result_data:
            points = [SamplingPoint(**p) for p in result_data['cleaned_points']]
            output_files.update(self._export_points(points, output_dir, prefix))

        if self.config.include_grid_data:
            if 'thickness_grids' in result_data:
                output_files.update(
                    self._export_grids(
                        result_data['thickness_grids'],
                        output_dir, f"{prefix}_thickness",
                        value_type='thickness'
                    )
                )
            if 'geotech_grids' in result_data:
                output_files.update(
                    self._export_geotech_grids(
                        result_data['geotech_grids'],
                        output_dir, f"{prefix}_geotech"
                    )
                )

        if self.config.include_contour_data:
            if 'stratum_contours' in result_data:
                output_files.update(
                    self._export_contours(
                        result_data['stratum_contours'],
                        output_dir, f"{prefix}_stratum_contours",
                        value_type='thickness'
                    )
                )
            if 'geotech_contours' in result_data:
                output_files.update(
                    self._export_geotech_contours(
                        result_data['geotech_contours'],
                        output_dir, f"{prefix}_geotech_contours"
                    )
                )

        output_files['metadata'] = self._export_metadata(
            result_data, output_dir, f"{prefix}_metadata"
        )

        if self.config.format == ExportFormat.SHAPEFILE:
            shp_files = self._export_shapefiles(result_data, output_dir, prefix)
            output_files.update(shp_files)

        if self.config.format == ExportFormat.VTK:
            vtk_files = self._export_vtk(result_data, output_dir, prefix)
            output_files.update(vtk_files)

        return output_files

    def _export_points(self, points: List[SamplingPoint],
                       output_dir: str, prefix: str) -> Dict[str, str]:
        files = {}

        if self.config.format in [ExportFormat.GEOJSON, ExportFormat.BOTH]:
            geojson_path = os.path.join(output_dir, f"{prefix}_points.geojson")
            geojson_data = points_to_geojson(points)
            with open(geojson_path, 'w', encoding='utf-8') as f:
                json.dump(geojson_data, f, ensure_ascii=False, indent=2)
            files['points_geojson'] = geojson_path

        if self.config.format in [ExportFormat.CSV, ExportFormat.EXCEL, ExportFormat.BOTH]:
            csv_path = os.path.join(output_dir, f"{prefix}_points.csv")
            base_columns = ['id', 'x', 'y', 'z', 'stratum', 'thickness']

            all_geotech_params = set()
            all_attributes = set()
            for p in points:
                all_geotech_params.update(p.geotech_params.keys())
                all_attributes.update(p.attributes.keys())

            sorted_geotech = sorted(all_geotech_params)
            sorted_attributes = sorted(all_attributes)
            all_columns = base_columns + sorted_geotech + sorted_attributes

            rows = []
            for p in points:
                row = {}
                for col in base_columns:
                    row[col] = getattr(p, col, None)
                for col in sorted_geotech:
                    row[col] = p.geotech_params.get(col)
                for col in sorted_attributes:
                    row[col] = p.attributes.get(col)
                rows.append(row)

            df = pd.DataFrame(rows, columns=all_columns)
            df.to_csv(csv_path, index=False, encoding='utf-8-sig')
            files['points_csv'] = csv_path

            if self.config.format == ExportFormat.EXCEL:
                xlsx_path = os.path.join(output_dir, f"{prefix}_points.xlsx")
                df.to_excel(xlsx_path, index=False)
                files['points_excel'] = xlsx_path

        return files

    def _export_grids(self, grids: Dict[str, Dict[str, Any]],
                      output_dir: str, prefix: str,
                      value_type: str = 'value') -> Dict[str, str]:
        files = {}

        for stratum, grid_data in grids.items():
            safe_stratum = stratum.replace('/', '_').replace('\\', '_')
            grid_x = np.array(grid_data['grid_x'])
            grid_y = np.array(grid_data['grid_y'])
            grid_values = np.array(grid_data['grid_values'])
            grid_std = np.array(grid_data.get('grid_std', np.zeros_like(grid_values)))

            if self.config.format in [ExportFormat.GEOJSON, ExportFormat.BOTH]:
                geojson_path = os.path.join(
                    output_dir, f"{prefix}_{safe_stratum}_grid.geojson"
                )
                geojson_data = self._grid_to_geojson(
                    grid_x, grid_y, grid_values, grid_std, stratum, value_type
                )
                with open(geojson_path, 'w', encoding='utf-8') as f:
                    json.dump(geojson_data, f, ensure_ascii=False, indent=2)
                files[f'grid_{safe_stratum}_geojson'] = geojson_path

            if self.config.format in [ExportFormat.CSV, ExportFormat.EXCEL, ExportFormat.BOTH]:
                csv_path = os.path.join(
                    output_dir, f"{prefix}_{safe_stratum}_grid.csv"
                )
                base_columns = ['x', 'y', value_type, f'{value_type}_std']
                rows = []
                for i in range(grid_x.shape[0]):
                    for j in range(grid_x.shape[1]):
                        rows.append({
                            'x': grid_x[i, j],
                            'y': grid_y[i, j],
                            value_type: grid_values[i, j],
                            f'{value_type}_std': grid_std[i, j]
                        })
                df = pd.DataFrame(rows, columns=base_columns)
                df.to_csv(csv_path, index=False, encoding='utf-8-sig')
                files[f'grid_{safe_stratum}_csv'] = csv_path

            npy_path = os.path.join(output_dir, f"{prefix}_{safe_stratum}_grid.npz")
            np.savez(npy_path,
                     grid_x=grid_x, grid_y=grid_y,
                     grid_values=grid_values, grid_std=grid_std)
            files[f'grid_{safe_stratum}_numpy'] = npy_path

        return files

    def _export_geotech_grids(self, grids: Dict[str, Dict[str, Dict[str, Any]]],
                              output_dir: str, prefix: str) -> Dict[str, str]:
        files = {}

        for stratum, params_data in grids.items():
            safe_stratum = stratum.replace('/', '_').replace('\\', '_')
            for param, grid_data in params_data.items():
                safe_param = param.replace('/', '_').replace('\\', '_')
                param_prefix = f"{prefix}_{safe_stratum}_{safe_param}"
                param_files = self._export_grids(
                    {param: grid_data}, output_dir, param_prefix, value_type=param
                )
                files.update(param_files)

        return files

    def _export_contours(self, contours: Dict[str, Dict[str, Any]],
                         output_dir: str, prefix: str,
                         value_type: str = 'thickness') -> Dict[str, str]:
        files = {}

        for stratum, contour_data in contours.items():
            safe_stratum = stratum.replace('/', '_').replace('\\', '_')
            feature_prefix = f"{prefix}_{safe_stratum}"

            if self.config.format in [ExportFormat.GEOJSON, ExportFormat.BOTH]:
                geojson_path = os.path.join(
                    output_dir, f"{feature_prefix}_contours.geojson"
                )
                geojson_data = self._contours_to_geojson(
                    contour_data, stratum, value_type
                )
                with open(geojson_path, 'w', encoding='utf-8') as f:
                    json.dump(geojson_data, f, ensure_ascii=False, indent=2)
                files[f'contours_{safe_stratum}_geojson'] = geojson_path

            if self.config.format in [ExportFormat.CSV, ExportFormat.EXCEL, ExportFormat.BOTH]:
                csv_path = os.path.join(
                    output_dir, f"{feature_prefix}_contours.csv"
                )
                rows = []
                for idx, contour in enumerate(contour_data.get('contours', [])):
                    coords = contour['coordinates']
                    for pt_idx, pt in enumerate(coords):
                        rows.append({
                            'contour_id': idx,
                            'point_idx': pt_idx,
                            'x': pt[0],
                            'y': pt[1],
                            'level': contour['level'],
                            'length': contour['length'],
                            'is_closed': contour['is_closed'],
                            'stratum': stratum,
                            'value_type': value_type
                        })
                df = pd.DataFrame(rows)
                df.to_csv(csv_path, index=False, encoding='utf-8-sig')
                files[f'contours_{safe_stratum}_csv'] = csv_path

        return files

    def _export_geotech_contours(self, contours: Dict[str, Dict[str, Dict[str, Any]]],
                                 output_dir: str, prefix: str) -> Dict[str, str]:
        files = {}

        for stratum, params_data in contours.items():
            safe_stratum = stratum.replace('/', '_').replace('\\', '_')
            for param, contour_data in params_data.items():
                safe_param = param.replace('/', '_').replace('\\', '_')
                param_prefix = f"{prefix}_{safe_stratum}_{safe_param}"
                param_files = self._export_contours(
                    {param: contour_data}, output_dir, param_prefix, value_type=param
                )
                files.update(param_files)

        return files

    def _grid_to_geojson(self, grid_x: np.ndarray, grid_y: np.ndarray,
                         grid_values: np.ndarray, grid_std: np.ndarray,
                         stratum: str, value_type: str) -> Dict[str, Any]:
        features = []

        for i in range(grid_x.shape[0] - 1):
            for j in range(grid_x.shape[1] - 1):
                polygon_coords = [
                    [grid_x[i, j], grid_y[i, j]],
                    [grid_x[i, j + 1], grid_y[i, j + 1]],
                    [grid_x[i + 1, j + 1], grid_y[i + 1, j + 1]],
                    [grid_x[i + 1, j], grid_y[i + 1, j]],
                    [grid_x[i, j], grid_y[i, j]]
                ]

                avg_value = np.mean([
                    grid_values[i, j], grid_values[i, j + 1],
                    grid_values[i + 1, j + 1], grid_values[i + 1, j]
                ])
                avg_std = np.mean([
                    grid_std[i, j], grid_std[i, j + 1],
                    grid_std[i + 1, j + 1], grid_std[i + 1, j]
                ])

                feature = OrderedDict([
                    ('type', 'Feature'),
                    ('geometry', OrderedDict([
                        ('type', 'Polygon'),
                        ('coordinates', [polygon_coords])
                    ])),
                    ('properties', OrderedDict([
                        ('stratum', stratum),
                        (value_type, float(avg_value)),
                        (f'{value_type}_std', float(avg_std)),
                        ('cell_i', i),
                        ('cell_j', j)
                    ]))
                ])
                features.append(feature)

        return OrderedDict([
            ('type', 'FeatureCollection'),
            ('crs', OrderedDict([
                ('type', 'name'),
                ('properties', {'name': self.config.crs})
            ])),
            ('features', features)
        ])

    def _contours_to_geojson(self, contour_data: Dict[str, Any],
                             stratum: str, value_type: str) -> Dict[str, Any]:
        features = []

        for contour in contour_data.get('contours', []):
            coords = contour['coordinates']
            if len(coords) < 2:
                continue

            geometry_type = 'Polygon' if contour['is_closed'] else 'LineString'
            geometry_coords = [coords] if geometry_type == 'Polygon' else coords

            feature = OrderedDict([
                ('type', 'Feature'),
                ('geometry', OrderedDict([
                    ('type', geometry_type),
                    ('coordinates', geometry_coords)
                ])),
                ('properties', OrderedDict([
                    ('stratum', stratum),
                    ('value_type', value_type),
                    ('level', float(contour['level'])),
                    ('length', float(contour['length'])),
                    ('is_closed', bool(contour['is_closed'])),
                    ('num_points', int(contour['num_points']))
                ]))
            ])
            features.append(feature)

        return OrderedDict([
            ('type', 'FeatureCollection'),
            ('crs', OrderedDict([
                ('type', 'name'),
                ('properties', {'name': self.config.crs})
            ])),
            ('features', features)
        ])

    def _export_metadata(self, result_data: Dict[str, Any],
                         output_dir: str, prefix: str) -> str:
        metadata = {
            'task_id': result_data.get('task_id'),
            'export_timestamp': datetime.now().isoformat(),
            'export_format': self.config.format.value if hasattr(self.config.format, 'value') else self.config.format,
            'crs': self.config.crs,
            'includes': {
                'raw_points': self.config.include_raw_points,
                'grid_data': self.config.include_grid_data,
                'contour_data': self.config.include_contour_data
            },
            'summary': {
                'num_cleaned_points': len(result_data.get('cleaned_points', [])),
                'num_strata': len(result_data.get('thickness_grids', {})),
                'num_geotech_params': len(result_data.get('geotech_grids', {})),
                'preprocessing_stats': result_data.get('preprocessing_stats', {}),
                'output_files': list(result_data.get('output_files', {}).keys())
            }
        }

        metadata_path = os.path.join(output_dir, f"{prefix}.json")
        with open(metadata_path, 'w', encoding='utf-8') as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)

        return metadata_path

    def _export_shapefiles(self, result_data: Dict[str, Any],
                           output_dir: str, prefix: str) -> Dict[str, str]:
        files = {}

        try:
            import geopandas as gpd
            from shapely.geometry import Point, LineString, Polygon

            if self.config.include_raw_points and 'cleaned_points' in result_data:
                points = [SamplingPoint(**p) for p in result_data['cleaned_points']]
                geometries = [Point(p.x, p.y) for p in points]
                data = []
                for p in points:
                    row = {
                        'id': p.id,
                        'stratum': p.stratum,
                        'thickness': p.thickness
                    }
                    row.update(p.geotech_params)
                    data.append(row)
                gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=self.config.crs)
                shp_path = os.path.join(output_dir, f"{prefix}_points.shp")
                gdf.to_file(shp_path)
                files['points_shapefile'] = shp_path

            if self.config.include_contour_data and 'stratum_contours' in result_data:
                for stratum, contour_data in result_data['stratum_contours'].items():
                    safe_stratum = stratum.replace('/', '_').replace('\\', '_')
                    geometries = []
                    data = []
                    for contour in contour_data.get('contours', []):
                        coords = contour['coordinates']
                        if len(coords) < 2:
                            continue
                        if contour['is_closed']:
                            geometries.append(Polygon(coords))
                        else:
                            geometries.append(LineString(coords))
                        data.append({
                            'level': float(contour['level']),
                            'length': float(contour['length']),
                            'is_closed': bool(contour['is_closed']),
                            'stratum': stratum
                        })
                    if geometries:
                        gdf = gpd.GeoDataFrame(data, geometry=geometries, crs=self.config.crs)
                        shp_path = os.path.join(
                            output_dir, f"{prefix}_contours_{safe_stratum}.shp"
                        )
                        gdf.to_file(shp_path)
                        files[f'contours_{safe_stratum}_shapefile'] = shp_path

        except ImportError:
            pass

        return files

    def _export_vtk(self, result_data: Dict[str, Any],
                    output_dir: str, prefix: str) -> Dict[str, str]:
        files = {}

        try:
            if self.config.include_grid_data and 'thickness_grids' in result_data:
                for stratum, grid_data in result_data['thickness_grids'].items():
                    safe_stratum = stratum.replace('/', '_').replace('\\', '_')
                    vtk_path = os.path.join(
                        output_dir, f"{prefix}_thickness_{safe_stratum}.vtk"
                    )
                    self._write_vtk_structured_grid(grid_data, vtk_path, stratum, 'thickness')
                    files[f'vtk_thickness_{safe_stratum}'] = vtk_path

            if self.config.include_grid_data and 'geotech_grids' in result_data:
                for stratum, params_data in result_data['geotech_grids'].items():
                    safe_stratum = stratum.replace('/', '_').replace('\\', '_')
                    for param, grid_data in params_data.items():
                        safe_param = param.replace('/', '_').replace('\\', '_')
                        vtk_path = os.path.join(
                            output_dir, f"{prefix}_geotech_{safe_stratum}_{safe_param}.vtk"
                        )
                        self._write_vtk_structured_grid(grid_data, vtk_path, stratum, param)
                        files[f'vtk_geotech_{safe_stratum}_{safe_param}'] = vtk_path

        except Exception as e:
            print(f"VTK export warning: {e}")

        return files

    def _write_vtk_structured_grid(self, grid_data: Dict[str, Any],
                                   filepath: str, stratum: str,
                                   value_name: str):
        grid_x = np.array(grid_data['grid_x'])
        grid_y = np.array(grid_data['grid_y'])
        grid_values = np.array(grid_data['grid_values'])
        grid_std = np.array(grid_data.get('grid_std', np.zeros_like(grid_values)))

        nx, ny = grid_x.shape
        nz = 1

        with open(filepath, 'w') as f:
            f.write("# vtk DataFile Version 3.0\n")
            f.write(f"Geological {value_name} for {stratum}\n")
            f.write("ASCII\n")
            f.write("DATASET STRUCTURED_GRID\n")
            f.write(f"DIMENSIONS {nx} {ny} {nz}\n")
            f.write(f"POINTS {nx * ny * nz} float\n")

            for j in range(ny):
                for i in range(nx):
                    f.write(f"{grid_x[j, i]} {grid_y[j, i]} 0.0\n")

            f.write(f"\nPOINT_DATA {nx * ny * nz}\n")
            f.write(f"SCALARS {value_name} float 1\n")
            f.write("LOOKUP_TABLE default\n")

            for j in range(ny):
                for i in range(nx):
                    f.write(f"{grid_values[j, i]}\n")

            f.write(f"\nSCALARS {value_name}_std float 1\n")
            f.write("LOOKUP_TABLE default\n")

            for j in range(ny):
                for i in range(nx):
                    f.write(f"{grid_std[j, i]}\n")

    def to_dataframe(self, result_data: Dict[str, Any]) -> Dict[str, pd.DataFrame]:
        dfs = {}

        if 'cleaned_points' in result_data:
            points = [SamplingPoint(**p) for p in result_data['cleaned_points']]
            rows = []
            for p in points:
                row = {
                    'id': p.id, 'x': p.x, 'y': p.y, 'z': p.z,
                    'stratum': p.stratum, 'thickness': p.thickness
                }
                row.update(p.geotech_params)
                row.update(p.attributes)
                rows.append(row)
            dfs['points'] = pd.DataFrame(rows)

        return dfs
