#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
核心算法测试脚本
"""
import sys
sys.path.insert(0, '.')

import numpy as np
from backend.models.schemas import SamplingPoint
from backend.preprocessing.data_preprocessor import DataPreprocessor
from backend.services.stratigraphy import StratumCalculator
from backend.algorithms.contour import ContourCalculator
from backend.export.exporter import ResultExporter

def test_all_algorithms():
    print("=" * 60)
    print("核心算法模块测试")
    print("=" * 60)

    print("\n1. 创建测试数据...")
    np.random.seed(42)
    points = []
    for i in range(30):
        x = 116.397 + np.random.uniform(0, 0.005)
        y = 39.908 + np.random.uniform(0, 0.005)
        thickness = 2.0 + np.random.normal(0, 0.5)
        stratum = '粉质黏土' if i % 2 == 0 else '粉土'
        point = SamplingPoint(
            id=f'TEST{i:03d}',
            x=float(x),
            y=float(y),
            z=float(45.0 + np.random.normal(0, 1)),
            stratum=stratum,
            thickness=float(thickness),
            geotech_params={
                '承载力_kPa': float(180 + np.random.normal(0, 20)),
                '压缩模量_MPa': float(12 + np.random.normal(0, 2)),
                '内摩擦角_°': float(20 + np.random.normal(0, 2)),
                '粘聚力_kPa': float(30 + np.random.normal(0, 5))
            }
        )
        points.append(point)
    print(f"   ✓ 创建了 {len(points)} 个测试采样点")

    print("\n2. 测试数据清洗算法...")
    cleaner = DataPreprocessor()
    cleaned_points, stats = cleaner.process(points)
    print(f"   ✓ 数据清洗: {len(points)} -> {len(cleaned_points)} 个点")
    print(f"     原始点数: {stats['cleaning']['original_count']}")
    print(f"     清洗后: {stats['cleaning']['final_count']}")
    print(f"     移除: {stats['cleaning']['removed_count']}")
    if 'duplicates_removed' in stats['cleaning']:
        print(f"     重复点: {stats['cleaning']['duplicates_removed']}")
    if 'outliers_removed' in stats['cleaning']:
        print(f"     异常值: {stats['cleaning']['outliers_removed']}")

    print("\n3. 测试克里金插值算法...")
    stratum_calc = StratumCalculator()
    thickness_grids = stratum_calc.calculate_thickness(cleaned_points)
    print(f"   ✓ 克里金插值完成，共 {len(thickness_grids)} 个地层")
    for stratum, data in thickness_grids.items():
        stats_data = data['statistics']
        print(f"     {stratum}:")
        print(f"       网格分辨率: {data['resolution']}")
        print(f"       均值: {stats_data['mean']:.2f} m")
        print(f"       范围: {stats_data['min']:.2f} - {stats_data['max']:.2f} m")
        print(f"       标准差: {stats_data['std']:.2f} m")
        print(f"       变异函数: {data.get('variogram', {}).get('model', 'spherical')}")

    print("\n4. 测试等值线计算算法...")
    contour_calc = ContourCalculator()
    contours = contour_calc.calculate_stratum_contours(thickness_grids)
    print(f"   ✓ 等值线计算完成")
    for stratum, data in contours.items():
        print(f"     {stratum}:")
        print(f"       等值线条数: {len(data['contours'])}")
        print(f"       等值线级数: {len(data['levels'])}")
        print(f"       总长度: {data['statistics']['total_length']:.2f}")

    print("\n5. 测试结果导出模块...")
    exporter = ResultExporter()
    result_data = {
        'task_id': 'test_task_001',
        'cleaned_points': [p.__dict__ for p in cleaned_points],
        'thickness_grids': thickness_grids,
        'stratum_contours': contours,
        'preprocessing_stats': stats
    }
    output_files = exporter.export_all(result_data)
    print(f"   ✓ 结果导出完成，生成 {len(output_files)} 个文件")
    for key, path in output_files.items():
        print(f"     {key}: {path}")

    print("\n" + "=" * 60)
    print("所有算法测试通过！ ✓")
    print("=" * 60)

    return True

if __name__ == '__main__':
    try:
        success = test_all_algorithms()
        sys.exit(0 if success else 1)
    except Exception as e:
        print(f"\n❌ 测试失败: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
