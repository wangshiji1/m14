# 分布式地质科学计算平台

基于 Python + Celery 构建的分布式科学计算平台，专用于地质勘探数据处理与分析。

## ✨ 功能特性

### 核心算法模块
- **数据清洗算法**：去重、异常值检测（IQR/Z-score/空间距离法）、缺失值填充（IDW/均值/中位数）、坐标验证
- **克里金插值算法**：支持球形、指数、高斯、线性、幂函数等变异函数模型，普通克里金插值，交叉验证
- **等值线计算算法**：Marching Squares 算法、等值线自动闭合、线段合并、等值面填充

### 业务功能
- 野外勘探点位数据导入（CSV/Excel/JSON/GeoJSON）
- 地层厚度批量计算与等值面生成
- 岩土参数（承载力、压缩模量、内摩擦角、粘聚力等）插值计算
- 分布式任务调度与并行计算
- 结果导出为专用地质数据格式（GeoJSON/Shapefile/CSV/Excel/VTK）

### 前端界面
- 参数可视化配置
- 计算任务提交与状态监控
- 原始点位地图展示（Leaflet）
- 热力图与等值线可视化

## 🏗️ 项目结构

```
m14/
├── config/                     # 配置模块
│   ├── __init__.py
│   ├── celery_config.py       # Celery 配置
│   └── settings.py            # 系统设置
├── backend/
│   ├── algorithms/            # 三大核心算法
│   │   ├── __init__.py
│   │   ├── data_cleaning.py   # 数据清洗算法
│   │   ├── kriging.py         # 克里金插值算法
│   │   └── contour.py         # 等值线计算算法
│   ├── preprocessing/         # 数据预处理
│   │   ├── __init__.py
│   │   └── data_preprocessor.py
│   ├── parallel/              # 并行计算
│   │   ├── __init__.py
│   │   └── tasks.py           # Celery 任务定义
│   ├── export/                # 结果导出
│   │   ├── __init__.py
│   │   └── exporter.py        # 多格式导出
│   ├── scheduler/             # 任务调度
│   │   ├── __init__.py
│   │   └── scheduler.py       # 任务管理器
│   ├── services/              # 业务逻辑
│   │   ├── __init__.py
│   │   ├── stratigraphy.py    # 地层计算服务
│   │   └── geotech.py         # 岩土参数计算服务
│   ├── models/                # 数据模型
│   │   ├── __init__.py
│   │   └── schemas.py         # 数据类定义
│   └── utils/                 # 工具函数
│       ├── __init__.py
│       └── helpers.py
├── api/                       # API 服务
│   ├── __init__.py
│   └── app.py                # Flask 应用
├── frontend/                  # 前端界面
│   ├── templates/
│   │   └── index.html
│   └── static/
│       ├── css/
│       │   └── style.css
│       └── js/
│           └── app.js
├── data/
│   ├── input/                 # 输入数据目录
│   └── output/                # 输出结果目录
├── requirements.txt           # Python 依赖
├── .env                       # 环境变量
├── celery_worker.py           # Celery Worker 入口
├── run.py                     # API 服务入口
└── README.md
```

## 🚀 快速开始

### 环境要求
- Python 3.8+
- Redis 6.0+（Celery 消息代理）

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 启动 Redis

Windows 系统可使用：
```bash
# 使用 Docker
docker run -d -p 6379:6379 redis

# 或下载 Windows 版 Redis 并启动
redis-server
```

### 3. 启动 Celery Worker

```bash
# 启动单个 worker（处理所有队列）
python celery_worker.py

# 或按队列启动多个 worker
python celery_worker.py preprocessing 2
python celery_worker.py computing 4
python celery_worker.py export,scheduling 2
```

### 4. 启动 API 服务

```bash
python run.py
```

### 5. 访问前端界面

打开浏览器访问：http://localhost:5000

## 📊 使用指南

### 数据格式要求

平台支持以下数据格式，可下载模板查看详情：

| 字段 | 说明 | 示例 |
|------|------|------|
| id | 点位编号 | BH001 |
| x | X坐标/经度 | 116.397 |
| y | Y坐标/纬度 | 39.908 |
| z | 高程（可选） | 45.2 |
| stratum | 地层名称 | 粉质黏土 |
| thickness | 地层厚度(m) | 2.5 |
| *参数名* | 岩土参数值 | 承载力_kPa: 180 |

### 计算流程

1. **导入数据**：上传勘探点位数据文件（CSV/Excel/JSON）
2. **数据预览**：查看清洗效果，调整清洗参数
3. **参数配置**：设置克里金插值、等值线计算、导出格式等参数
4. **提交任务**：分布式计算，实时查看任务状态
5. **结果查看**：查看统计数据，下载多种格式结果
6. **地图可视化**：在地图上查看点位、热力图、等值线

### API 接口

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/health` | GET | 健康检查 |
| `/api/data/upload` | POST | 上传数据文件 |
| `/api/data/preview` | POST | 预览数据清洗效果 |
| `/api/data/template` | GET | 下载数据模板 |
| `/api/calculate` | POST | 提交计算任务 |
| `/api/tasks` | GET | 获取任务列表 |
| `/api/tasks/<id>` | GET | 获取任务结果 |
| `/api/tasks/<id>/status` | GET | 获取任务状态 |
| `/api/tasks/<id>/cancel` | POST | 取消任务 |
| `/api/tasks/<id>/retry` | POST | 重试失败任务 |
| `/api/tasks/<id>/files` | GET | 获取输出文件列表 |
| `/api/tasks/<id>/download/<type>` | GET | 下载结果文件 |
| `/api/config/defaults` | GET | 获取默认配置 |

## 🔧 核心算法说明

### 1. 数据清洗算法

- **去重处理**：基于坐标精度和地层名称去除重复点
- **异常值检测**：
  - IQR 四分位距法：使用四分位距识别异常值
  - Z-score 法：基于标准差识别异常值
  - 空间距离法：基于 K 近邻平均距离识别空间异常点
- **缺失值填充**：
  - IDW 反距离加权法：根据距离加权插值
  - 均值/中位数法：使用邻域统计量填充
- **数据验证**：坐标有效性、空间范围、最小样本量检查

### 2. 克里金插值算法

普通克里金（Ordinary Kriging）插值公式：

```
Z*(x0) = Σ λi * Z(xi)
```

其中：
- `Z*(x0)` 为待估点插值
- `λi` 为权重系数
- `Z(xi)` 为已知点观测值

**变异函数模型**：
- 球形模型（Spherical）
- 指数模型（Exponential）
- 高斯模型（Gaussian）
- 线性模型（Linear）
- 幂函数模型（Power）

### 3. 等值线计算算法

- **Marching Squares 算法**：遍历网格单元，根据顶点值与等值线的关系生成线段
- **等值线连接**：将相邻线段连接成完整等值线
- **自动闭合**：对落在边界上的等值线进行闭合处理
- **等值面填充**：生成分级填充的多边形区域

## 📈 输出格式说明

### 1. GeoJSON
标准地理 JSON 格式，包含点、线、面要素及属性信息。

### 2. Shapefile
ESRI Shapefile 格式，包含 `.shp`, `.shx`, `.dbf`, `.prj` 文件，可直接导入 ArcGIS、QGIS 等 GIS 软件。

### 3. CSV/Excel
表格格式，方便进行后续统计分析。

### 4. VTK
可视化工具包格式，可导入 ParaView 进行三维可视化。

## 🔍 任务调度说明

### 队列设计

| 队列 | 用途 | 建议并发数 |
|------|------|------------|
| preprocessing | 数据预处理 | 2 |
| computing | 插值与等值线计算 | 4-8 |
| export | 结果导出 | 2 |
| scheduling | 任务编排 | 1 |

### 任务工作流

```
提交任务 → 数据清洗 → 克里金插值 → 等值线计算 → 结果导出
           ↓            ↓            ↓            ↓
        并行处理    按地层并行    按参数并行    多格式导出
```

## 🛠️ 配置说明

可通过 `.env` 文件配置：

```env
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/0
CELERY_RESULT_BACKEND=redis://localhost:6379/0
FLASK_HOST=0.0.0.0
FLASK_PORT=5000
DATA_INPUT_DIR=./data/input
DATA_OUTPUT_DIR=./data/output
```

## 🔗 技术栈

### 后端
- **Python 3.8+**
- **Celery 5.3+**：分布式任务队列
- **Redis**：消息代理与结果存储
- **Flask 3.0+**：Web 框架
- **NumPy/SciPy**：数值计算
- **scikit-learn**：机器学习工具
- **PyKrige**：克里金插值参考
- **Shapely/GeoPandas**：空间数据处理
- **Rasterio**：栅格数据处理
- **Pandas**：数据分析
- **OpenPyXL/xlrd**：Excel 文件处理

### 前端
- **Leaflet 1.9+**：交互式地图
- **原生 JavaScript**：无框架依赖
- **响应式设计**：支持多端访问

## 📝 注意事项

1. **数据量要求**：每个地层至少需要 3 个有效采样点才能进行克里金插值
2. **坐标系统**：默认使用 WGS84 (EPSG:4326)，可根据需要修改
3. **内存占用**：大网格分辨率会增加内存使用，建议根据数据量调整
4. **任务超时**：长时间运行的任务建议适当增加超时时间
5. **备份机制**：重要数据请定期备份 `data` 目录

## 🤝 扩展开发

### 添加新的变异函数模型
在 `backend/algorithms/kriging.py` 的 `_variogram` 方法中添加新的模型实现。

### 添加新的导出格式
在 `backend/export/exporter.py` 中添加新的导出方法。

### 添加新的岩土参数计算
在 `backend/services/geotech.py` 中添加新的计算方法。

## 📄 许可证

MIT License

## 📞 问题反馈

如有问题或建议，欢迎提交 Issue。
