#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
修复效果快速验证测试
"""
import sys
sys.path.insert(0, '.')

import json
import numpy as np
import pandas as pd
from backend.models.schemas import SamplingPoint, TaskStatus
from backend.algorithms.kriging import KrigingInterpolator
from backend.export.exporter import ResultExporter


def test_sparse_kriging():
    """测试稀疏采样下克里金插值的稳定性"""
    print("=" * 60)
    print("1. 测试稀疏采样克里金插值稳定性")
    print("=" * 60)

    np.random.seed(42)

    test_cases = [
        (3, "3个采样点(极端稀疏)"),
        (5, "5个采样点(稀疏)"),
        (10, "10个采样点(较稀疏)"),
    ]

    all_passed = True
    for n_points, desc in test_cases:
        print(f"\n{desc}:")
        coords = np.random.uniform(0, 0.01, (n_points, 2)) + [116.397, 39.908]
        values = np.random.normal(2.0, 0.5, n_points)

        points = []
        for i in range(n_points):
            point = SamplingPoint(
                id=f'TEST{i:03d}',
                x=float(coords[i, 0]),
                y=float(coords[i, 1]),
                thickness=float(values[i]),
                stratum='Test'
            )
            points.append(point)

        kriging = KrigingInterpolator()
        thickness_grids = kriging.interpolate_thickness(points)

        if 'Test' not in thickness_grids:
            print(f"  ❌ 插值失败，点数不足")
            all_passed = False
            continue

        gv = np.array(thickness_grids['Test']['grid_values'])
        input_min = values.min()
        input_max = values.max()
        output_min = gv.min()
        output_max = gv.max()

        exceed_high = np.sum(gv > input_max * 1.5)
        exceed_low = np.sum(gv < input_min * 0.5)
        nan_count = np.sum(~np.isfinite(gv))

        print(f"  输入范围: {input_min:.2f} - {input_max:.2f}")
        print(f"  输出范围: {output_min:.2f} - {output_max:.2f}")
        print(f"  超出范围点数: {exceed_high + exceed_low}")
        print(f"  NaN点数: {nan_count}")

        if exceed_high == 0 and exceed_low == 0 and nan_count == 0:
            print(f"  ✓ 插值稳定，符合地质规律")
        else:
            print(f"  ⚠️  存在数值异常")
            all_passed = False

    return all_passed


def test_export_field_order():
    """测试导出文件字段顺序"""
    print("\n" + "=" * 60)
    print("2. 测试导出文件字段顺序")
    print("=" * 60)

    np.random.seed(42)
    points = []
    for i in range(5):
        point = SamplingPoint(
            id=f'TEST{i:03d}',
            x=float(116.397 + np.random.uniform(0, 0.005)),
            y=float(39.908 + np.random.uniform(0, 0.005)),
            z=float(45.0 + np.random.normal(0, 1)),
            stratum='粉质黏土' if i % 2 == 0 else '粉土',
            thickness=float(2.0 + np.random.normal(0, 0.3)),
            geotech_params={
                'z_carry_kPa': float(180 + np.random.normal(0, 20)),
                'compression_modulus_MPa': float(12 + np.random.normal(0, 2)),
                'friction_angle_deg': float(20 + np.random.normal(0, 2)),
                'cohesion_kPa': float(30 + np.random.normal(0, 5))
            },
            attributes={'remark': f'点{i}', 'quality': 'good'}
        )
        points.append(point)

    exporter = ResultExporter()
    result_data = {
        'task_id': 'field_order_test_001',
        'cleaned_points': [p.__dict__ for p in points],
    }

    output_files = exporter.export_all(result_data)
    print(f"\n生成文件: {len(output_files)} 个")

    all_passed = True

    # 检查CSV字段顺序
    if 'points_csv' in output_files:
        csv_path = output_files['points_csv']
        df = pd.read_csv(csv_path)
        print(f"\nCSV字段顺序:")
        for i, col in enumerate(df.columns):
            print(f"  {i+1}. {col}")

        expected_order = ['id', 'x', 'y', 'z', 'stratum', 'thickness']
        geotech_cols = sorted(['z_carry_kPa', 'compression_modulus_MPa', 'friction_angle_deg', 'cohesion_kPa'])
        attr_cols = sorted(['remark', 'quality'])
        all_expected = expected_order + geotech_cols + attr_cols

        is_order_correct = list(df.columns) == all_expected
        if is_order_correct:
            print("\n  ✓ CSV字段顺序正确，符合专业软件要求")
        else:
            print(f"\n  ⚠️  CSV字段顺序与预期有差异")
            all_passed = False

    # 检查GeoJSON字段顺序
    if 'points_geojson' in output_files:
        geojson_path = output_files['points_geojson']
        with open(geojson_path, 'r', encoding='utf-8') as f:
            geojson_data = json.loads(f.read())

        if len(geojson_data['features']) > 0:
            feature = geojson_data['features'][0]
            keys = list(feature.keys())
            geom_keys = list(feature['geometry'].keys())

            print(f"\nGeoJSON结构顺序:")
            print(f"  Feature: {keys}")
            print(f"  Geometry: {geom_keys}")

            correct_order = (
                keys == ['type', 'geometry', 'properties'] and
                geom_keys == ['type', 'coordinates']
            )

            if correct_order:
                print("\n  ✓ GeoJSON字段顺序正确，符合OGC标准")
            else:
                print("\n  ⚠️  GeoJSON字段顺序与标准有差异")
                all_passed = False

    return all_passed


def test_kriging_weights():
    """测试克里金权重约束"""
    print("\n" + "=" * 60)
    print("3. 测试克里金权重约束")
    print("=" * 60)

    np.random.seed(42)
    coords = np.array([
        [116.397, 39.908],
        [116.403, 39.908],
        [116.397, 39.911],
    ])
    values = np.array([1.0, 5.0, 3.0])

    points = []
    for i in range(3):
        point = SamplingPoint(
            id=f'TEST{i:03d}',
            x=float(coords[i, 0]),
            y=float(coords[i, 1]),
            thickness=float(values[i]),
            stratum='Test'
        )
        points.append(point)

    kriging = KrigingInterpolator()
    thickness_grids = kriging.interpolate_thickness(points)
    gv = np.array(thickness_grids['Test']['grid_values'])

    print(f"输入值: {values}")
    print(f"输出范围: {gv.min():.3f} - {gv.max():.3f}")
    print(f"均值: {gv.mean():.3f}")

    # 检查是否有不合理的突变
    grad = np.gradient(gv)
    max_grad = max(np.max(np.abs(grad[0])), np.max(np.abs(grad[1])))
    print(f"最大梯度: {max_grad:.4f}")

    passed = gv.min() >= 1.0 and gv.max() <= 5.0
    if passed:
        print("✓ 权重约束有效，无异常值")
    else:
        print("⚠️  存在超出范围的值")

    return passed


if __name__ == '__main__':
    print("\n" + "=" * 60)
    print("修复效果验证测试")
    print("=" * 60)

    all_passed = True

    all_passed &= test_sparse_kriging()
    all_passed &= test_export_field_order()
    all_passed &= test_kriging_weights()

    print("\n" + "=" * 60)
    if all_passed:
        print("✓ 所有修复验证通过！")
    else:
        print("⚠️  部分测试需要关注")
    print("=" * 60)

    sys.exit(0 if all_passed else 1)
