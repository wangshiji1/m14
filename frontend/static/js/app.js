class GeologicalComputingApp {
    constructor() {
        this.currentPoints = [];
        this.cleanedPoints = [];
        this.currentTaskId = null;
        this.map = null;
        this.pointsLayer = null;
        this.contoursLayer = null;
        this.heatmapLayer = null;
        this.strataColors = {};
        this.taskPollingInterval = null;
        this.init();
    }

    init() {
        this.initMap();
        this.bindEvents();
        this.loadDefaultConfig();
        this.startTaskPolling();
        this.refreshTaskList();
    }

    initMap() {
        this.map = L.map('map').setView([39.908, 116.397], 13);
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            attribution: '© OpenStreetMap contributors'
        }).addTo(this.map);

        this.pointsLayer = L.layerGroup().addTo(this.map);
        this.contoursLayer = L.layerGroup().addTo(this.map);
        this.heatmapLayer = L.layerGroup().addTo(this.map);
    }

    bindEvents() {
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.addEventListener('click', (e) => this.switchTab(e.target.dataset.tab));
        });

        const dropZone = document.getElementById('dropZone');
        const fileInput = document.getElementById('fileInput');

        dropZone.addEventListener('click', () => fileInput.click());
        dropZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropZone.classList.add('drag-over');
        });
        dropZone.addEventListener('dragleave', () => {
            dropZone.classList.remove('drag-over');
        });
        dropZone.addEventListener('drop', (e) => {
            e.preventDefault();
            dropZone.classList.remove('drag-over');
            if (e.dataTransfer.files.length) {
                this.handleFileUpload(e.dataTransfer.files[0]);
            }
        });
        fileInput.addEventListener('change', (e) => {
            if (e.target.files.length) {
                this.handleFileUpload(e.target.files[0]);
            }
        });

        document.getElementById('downloadTemplate').addEventListener('click', () => {
            window.location.href = '/api/data/template';
        });

        document.getElementById('refreshPreview').addEventListener('click', () => {
            this.previewData();
        });

        document.getElementById('outlierThreshold').addEventListener('input', (e) => {
            document.getElementById('thresholdValue').textContent = e.target.value;
        });

        document.getElementById('submitTask').addEventListener('click', () => {
            this.submitCalculation();
        });

        document.getElementById('toggleHeatmap').addEventListener('click', (e) => {
            e.target.classList.toggle('active');
            this.toggleHeatmap();
        });

        document.getElementById('toggleContours').addEventListener('click', (e) => {
            e.target.classList.toggle('active');
            this.toggleContours();
        });

        document.getElementById('clearMap').addEventListener('click', () => {
            this.clearMapLayers();
        });

        document.getElementById('closeDetail').addEventListener('click', () => {
            document.getElementById('taskDetail').style.display = 'none';
        });
    }

    switchTab(tabName) {
        document.querySelectorAll('.tab-btn').forEach(btn => {
            btn.classList.toggle('active', btn.dataset.tab === tabName);
        });
        document.querySelectorAll('.tab-pane').forEach(pane => {
            pane.classList.toggle('active', pane.id === tabName);
        });
    }

    async loadDefaultConfig() {
        try {
            const response = await fetch('/api/config/defaults');
            const config = await response.json();
        } catch (error) {
            console.error('加载默认配置失败:', error);
        }
    }

    async handleFileUpload(file) {
        this.showLoading('正在上传文件...');

        const formData = new FormData();
        formData.append('file', file);

        try {
            const response = await fetch('/api/data/upload', {
                method: 'POST',
                body: formData
            });

            const result = await response.json();

            if (result.success) {
                this.currentPoints = result.points;
                this.showToast(`成功加载 ${result.num_points} 个采样点`, 'success');
                this.displayDataPreview(result.points, result.points);
                this.displayPointsOnMap(result.points);
                this.updateStrataList(result.points);
            } else {
                this.showToast(result.error || '上传失败', 'error');
            }
        } catch (error) {
            this.showToast('上传失败: ' + error.message, 'error');
        } finally {
            this.hideLoading();
        }
    }

    async previewData() {
        if (!this.currentPoints.length) {
            this.showToast('请先导入数据', 'error');
            return;
        }

        this.showLoading('正在预览清洗效果...');

        const cleaningConfig = this.getCleaningConfig();

        try {
            const response = await fetch('/api/data/preview', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    points: this.currentPoints,
                    cleaning_config: cleaningConfig
                })
            });

            const result = await response.json();

            if (result.success) {
                this.cleanedPoints = result.cleaned_points;
                this.displayDataPreview(this.currentPoints, result.cleaned_points, result.statistics);
                this.displayPointsOnMap(result.cleaned_points);
                this.updateStrataList(result.cleaned_points);
                this.showToast(`数据清洗完成，保留 ${result.cleaned_count} 个点`, 'success');
            } else {
                this.showToast(result.error || '预览失败', 'error');
            }
        } catch (error) {
            this.showToast('预览失败: ' + error.message, 'error');
        } finally {
            this.hideLoading();
        }
    }

    displayDataPreview(original, cleaned, stats = null) {
        document.getElementById('dataPreview').style.display = 'block';
        document.getElementById('originalCount').textContent = original.length;
        document.getElementById('cleanedCount').textContent = cleaned.length;

        const table = document.getElementById('previewTable');
        const thead = table.querySelector('thead');
        const tbody = table.querySelector('tbody');

        if (cleaned.length === 0) return;

        const samplePoint = cleaned[0];
        const columns = ['id', 'x', 'y', 'z', 'stratum', 'thickness'];

        thead.innerHTML = '<tr>' + columns.map(col =>
            `<th>${this.getColumnName(col)}</th>`
        ).join('') + '</tr>';

        tbody.innerHTML = cleaned.slice(0, 20).map(point =>
            '<tr>' + columns.map(col => {
                let value = point[col];
                if (value === null || value === undefined) value = '-';
                if (typeof value === 'number') value = value.toFixed(4);
                return `<td>${value}</td>`;
            }).join('') + '</tr>'
        ).join('');

        if (cleaned.length > 20) {
            tbody.innerHTML += `<tr><td colspan="${columns.length}" style="text-align: center; color: #6c757d;">... 还有 ${cleaned.length - 20} 条数据</td></tr>`;
        }
    }

    getColumnName(col) {
        const names = {
            'id': '编号',
            'x': 'X坐标',
            'y': 'Y坐标',
            'z': 'Z坐标',
            'stratum': '地层',
            'thickness': '厚度(m)'
        };
        return names[col] || col;
    }

    generateStratumColor(stratum) {
        if (!this.strataColors[stratum]) {
            const colors = [
                '#e74c3c', '#3498db', '#2ecc71', '#f39c12', '#9b59b6',
                '#1abc9c', '#e67e22', '#34495e', '#16a085', '#d35400',
                '#8e44ad', '#27ae60', '#c0392b', '#2980b9', '#f1c40f'
            ];
            const index = Object.keys(this.strataColors).length % colors.length;
            this.strataColors[stratum] = colors[index];
        }
        return this.strataColors[stratum];
    }

    displayPointsOnMap(points) {
        this.pointsLayer.clearLayers();

        if (!points.length) return;

        const bounds = [];

        points.forEach(point => {
            const color = this.generateStratumColor(point.stratum || 'default');
            const marker = L.circleMarker([point.y, point.x], {
                radius: 6,
                fillColor: color,
                color: '#fff',
                weight: 2,
                opacity: 1,
                fillOpacity: 0.8
            });

            const popupContent = this.getPopupContent(point);
            marker.bindPopup(popupContent);

            this.pointsLayer.addLayer(marker);
            bounds.push([point.y, point.x]);
        });

        if (bounds.length > 1) {
            this.map.fitBounds(bounds, { padding: [50, 50] });
        }

        this.updateLegend();
    }

    getPopupContent(point) {
        let content = `<strong>${point.id}</strong><br/>`;
        content += `坐标: (${point.x.toFixed(4)}, ${point.y.toFixed(4)})<br/>`;
        if (point.z !== null && point.z !== undefined) {
            content += `高程: ${point.z.toFixed(2)} m<br/>`;
        }
        if (point.stratum) {
            content += `地层: ${point.stratum}<br/>`;
        }
        if (point.thickness !== null && point.thickness !== undefined) {
            content += `厚度: ${point.thickness.toFixed(2)} m<br/>`;
        }
        if (Object.keys(point.geotech_params || {}).length > 0) {
            content += '<br/><strong>岩土参数:</strong><br/>';
            for (const [key, value] of Object.entries(point.geotech_params)) {
                content += `${key}: ${value}<br/>`;
            }
        }
        return content;
    }

    updateStrataList(points) {
        const strataList = document.getElementById('strataList');
        const strata = {};

        points.forEach(point => {
            const s = point.stratum || '未分类';
            if (!strata[s]) strata[s] = 0;
            strata[s]++;
        });

        if (Object.keys(strata).length === 0) {
            strataList.innerHTML = '<p class="empty-text">请先导入数据</p>';
            return;
        }

        strataList.innerHTML = Object.entries(strata).map(([name, count]) => {
            const color = this.generateStratumColor(name);
            return `
                <div class="stratum-item" data-stratum="${name}" style="border-left-color: ${color};">
                    <div class="stratum-color" style="background: ${color};"></div>
                    <div class="stratum-info">
                        <div class="stratum-name">${name}</div>
                        <div class="stratum-count">${count} 个点</div>
                    </div>
                </div>
            `;
        }).join('');

        strataList.querySelectorAll('.stratum-item').forEach(item => {
            item.addEventListener('click', () => {
                this.filterPointsByStratum(item.dataset.stratum);
            });
        });
    }

    filterPointsByStratum(stratum) {
        const filtered = this.cleanedPoints.filter(p => (p.stratum || '未分类') === stratum);
        if (filtered.length > 0) {
            this.displayPointsOnMap(filtered);
            this.showToast(`显示 "${stratum}" 地层的 ${filtered.length} 个点`, 'info');
        }
    }

    updateLegend() {
        const legendContent = document.getElementById('legendContent');
        const entries = Object.entries(this.strataColors);

        if (entries.length === 0) {
            legendContent.innerHTML = '<p class="empty-text">暂无数据</p>';
            return;
        }

        legendContent.innerHTML = entries.map(([name, color]) => `
            <div class="legend-item">
                <div class="legend-color" style="background: ${color};"></div>
                <span>${name}</span>
            </div>
        `).join('');
    }

    getCleaningConfig() {
        return {
            remove_duplicates: document.getElementById('removeDuplicates').checked,
            remove_outliers: document.getElementById('removeOutliers').checked,
            outlier_method: document.getElementById('outlierMethod').value,
            outlier_threshold: parseFloat(document.getElementById('outlierThreshold').value),
            fill_missing: document.getElementById('fillMissing').checked,
            fill_method: document.getElementById('fillMethod').value,
            coordinate_precision: parseInt(document.getElementById('coordPrecision').value),
            min_points_per_stratum: 3,
            validate_spatial_range: true
        };
    }

    getKrigingConfig() {
        return {
            variogram_model: document.getElementById('variogramModel').value,
            nlags: parseInt(document.getElementById('nlags').value),
            grid_resolution: [
                parseInt(document.getElementById('gridX').value),
                parseInt(document.getElementById('gridY').value)
            ],
            buffer_ratio: parseFloat(document.getElementById('bufferRatio').value),
            exact_values: document.getElementById('exactValues').checked,
            pseudo_inv: true,
            enable_distance: false
        };
    }

    getContourConfig() {
        return {
            n_levels: parseInt(document.getElementById('contourLevels').value),
            smoothing: parseFloat(document.getElementById('smoothing').value),
            close_contours: document.getElementById('closeContours').checked,
            min_points_per_segment: 2,
            simplify_tolerance: 0.0
        };
    }

    getExportConfig() {
        return {
            format: document.getElementById('exportFormat').value,
            include_grid_data: document.getElementById('includeGrid').checked,
            include_contour_data: document.getElementById('includeContour').checked,
            include_raw_points: document.getElementById('includePoints').checked,
            crs: 'EPSG:4326'
        };
    }

    async submitCalculation() {
        const points = this.cleanedPoints.length > 0 ? this.cleanedPoints : this.currentPoints;

        if (!points.length) {
            this.showToast('请先导入数据', 'error');
            return;
        }

        const calcType = document.querySelector('input[name="calcType"]:checked').value;
        const taskName = document.getElementById('taskName').value || '未命名计算';
        const strataNames = document.getElementById('strataNames').value
            ? document.getElementById('strataNames').value.split(',').map(s => s.trim())
            : null;
        const paramNames = document.getElementById('paramNames').value
            ? document.getElementById('paramNames').value.split(',').map(s => s.trim())
            : null;

        const taskData = {
            name: taskName,
            points: points,
            calculation_type: calcType,
            cleaning_config: this.getCleaningConfig(),
            kriging_config: this.getKrigingConfig(),
            contour_config: this.getContourConfig(),
            export_config: this.getExportConfig(),
            strata_names: strataNames,
            geotech_param_names: paramNames
        };

        this.showLoading('正在提交计算任务...');

        try {
            const response = await fetch('/api/calculate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(taskData)
            });

            const result = await response.json();

            if (response.status === 202) {
                this.currentTaskId = result.task_id;
                this.showToast(`任务已提交，任务ID: ${result.task_id}`, 'success');
                this.switchTab('tasks');
                this.refreshTaskList();
            } else {
                this.showToast(result.error || '提交失败', 'error');
            }
        } catch (error) {
            this.showToast('提交失败: ' + error.message, 'error');
        } finally {
            this.hideLoading();
        }
    }

    startTaskPolling() {
        this.taskPollingInterval = setInterval(() => {
            this.refreshTaskStats();
        }, 5000);
    }

    async refreshTaskStats() {
        try {
            const response = await fetch('/api/tasks/stats');
            const stats = await response.json();

            document.getElementById('totalTasks').textContent = stats.total;
            document.getElementById('pendingTasks').textContent = stats.pending;
            document.getElementById('runningTasks').textContent = stats.running;
            document.getElementById('completedTasks').textContent = stats.completed;
            document.getElementById('failedTasks').textContent = stats.failed;
        } catch (error) {
            console.error('刷新任务统计失败:', error);
        }
    }

    async refreshTaskList() {
        try {
            const response = await fetch('/api/tasks?limit=50');
            const result = await response.json();

            const taskList = document.getElementById('taskList');

            if (!result.tasks || result.tasks.length === 0) {
                taskList.innerHTML = '<p class="empty-text">暂无任务</p>';
                return;
            }

            taskList.innerHTML = result.tasks.map(task => `
                <div class="task-item ${task.status}" data-task-id="${task.task_id}">
                    <div class="task-item-header">
                        <span class="task-item-name">${task.name}</span>
                        <span class="task-item-status">${this.getStatusText(task.status)}</span>
                    </div>
                    <div class="task-item-time">
                        创建时间: ${this.formatTime(task.created_at)}
                        ${task.completed_at ? `<br/>完成时间: ${this.formatTime(task.completed_at)}` : ''}
                        ${task.error_message ? `<br/><span style="color: #dc3545;">错误: ${task.error_message}</span>` : ''}
                    </div>
                </div>
            `).join('');

            taskList.querySelectorAll('.task-item').forEach(item => {
                item.addEventListener('click', () => {
                    this.showTaskDetail(item.dataset.taskId);
                });
            });
        } catch (error) {
            console.error('刷新任务列表失败:', error);
        }
    }

    getStatusText(status) {
        const texts = {
            'pending': '等待中',
            'running': '运行中',
            'completed': '已完成',
            'failed': '失败'
        };
        return texts[status] || status;
    }

    formatTime(timeStr) {
        if (!timeStr) return '-';
        const date = new Date(timeStr);
        return date.toLocaleString('zh-CN');
    }

    async showTaskDetail(taskId) {
        this.showLoading('正在加载任务详情...');

        try {
            const response = await fetch(`/api/tasks/${taskId}`);
            const result = await response.json();

            const detailContent = document.getElementById('taskDetailContent');
            const status = result.status;

            let content = '';

            if (status === 'completed') {
                content = this.renderCompletedTask(result);
            } else if (status === 'failed') {
                content = `
                    <div class="task-detail-section">
                        <h4>❌ 任务执行失败</h4>
                        <p style="color: #dc3545;">错误信息: ${result.error_message}</p>
                        ${result.traceback ? `<pre style="background: #f8f9fa; padding: 10px; border-radius: 4px; overflow-x: auto; font-size: 0.8rem;">${result.traceback}</pre>` : ''}
                    </div>
                `;
            } else {
                content = `
                    <div class="task-detail-section">
                        <h4>⏳ 任务 ${this.getStatusText(status)}</h4>
                        <p>任务ID: ${taskId}</p>
                        <p>请等待任务执行完成...</p>
                    </div>
                `;
            }

            content += `
                <div class="task-detail-section">
                    <button class="btn-secondary" onclick="app.cancelTask('${taskId}')" ${status === 'completed' || status === 'failed' ? 'disabled style="opacity: 0.5; cursor: not-allowed;"' : ''}>取消任务</button>
                    ${status === 'failed' ? `<button class="btn-secondary" onclick="app.retryTask('${taskId}')">重试任务</button>` : ''}
                </div>
            `;

            detailContent.innerHTML = content;
            document.getElementById('taskDetail').style.display = 'block';

            if (status === 'completed' && result.stratum_contours) {
                this.displayContoursOnMap(result.stratum_contours);
            }

            const filesResponse = await fetch(`/api/tasks/${taskId}/files`);
            const filesResult = await filesResponse.json();

            if (filesResult.files && filesResult.files.length > 0) {
                content += `
                    <div class="task-detail-section">
                        <h4>📁 输出文件</h4>
                        ${filesResult.files.map(file => `
                            <a class="download-btn" href="/api/tasks/${taskId}/download/${file.key.split('_')[0]}">
                                ${file.filename} (${this.formatFileSize(file.size)})
                            </a>
                        `).join('')}
                    </div>
                `;
                detailContent.innerHTML = content;
            }

        } catch (error) {
            this.showToast('加载详情失败: ' + error.message, 'error');
        } finally {
            this.hideLoading();
        }
    }

    renderCompletedTask(result) {
        let content = `
            <div class="task-detail-section">
                <h4>✅ 任务执行成功</h4>
                <p>清洗后点数: ${result.cleaned_points ? result.cleaned_points.length : 0}</p>
            </div>
        `;

        if (result.thickness_grids && Object.keys(result.thickness_grids).length > 0) {
            content += `
                <div class="task-detail-section">
                    <h4>📊 地层厚度计算结果</h4>
                    ${Object.entries(result.thickness_grids).map(([stratum, data]) => `
                        <p><strong>${stratum}:</strong></p>
                        <p style="padding-left: 15px;">
                            均值: ${data.statistics.mean.toFixed(2)} m<br/>
                            范围: ${data.statistics.min.toFixed(2)} - ${data.statistics.max.toFixed(2)} m<br/>
                            标准差: ${data.statistics.std.toFixed(2)} m
                        </p>
                    `).join('')}
                </div>
            `;
        }

        if (result.geotech_grids && Object.keys(result.geotech_grids).length > 0) {
            content += `
                <div class="task-detail-section">
                    <h4>📊 岩土参数计算结果</h4>
                    ${Object.entries(result.geotech_grids).map(([stratum, params]) => `
                        <p><strong>${stratum}:</strong></p>
                        ${Object.entries(params).map(([param, data]) => `
                            <p style="padding-left: 15px;">
                                ${param}: 均值 ${data.statistics.mean.toFixed(2)}, 
                                范围 ${data.statistics.min.toFixed(2)} - ${data.statistics.max.toFixed(2)}
                            </p>
                        `).join('')}
                    `).join('')}
                </div>
            `;
        }

        if (result.preprocessing_stats) {
            content += `
                <div class="task-detail-section">
                    <h4>🔍 数据清洗统计</h4>
                    ${result.preprocessing_stats.cleaning ? `
                        <p>原始点数: ${result.preprocessing_stats.cleaning.original_count}</p>
                        <p>清洗后点数: ${result.preprocessing_stats.cleaning.final_count}</p>
                        <p>移除点数: ${result.preprocessing_stats.cleaning.removed_count}</p>
                        ${result.preprocessing_stats.cleaning.duplicates_removed ? `<p>重复点: ${result.preprocessing_stats.cleaning.duplicates_removed}</p>` : ''}
                        ${result.preprocessing_stats.cleaning.outliers_removed ? `<p>异常值: ${result.preprocessing_stats.cleaning.outliers_removed}</p>` : ''}
                    ` : ''}
                </div>
            `;
        }

        return content;
    }

    formatFileSize(bytes) {
        if (bytes < 1024) return bytes + ' B';
        if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
        return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
    }

    async cancelTask(taskId) {
        if (!confirm('确定要取消此任务吗？')) return;

        try {
            const response = await fetch(`/api/tasks/${taskId}/cancel`, {
                method: 'POST'
            });
            const result = await response.json();

            if (result.success) {
                this.showToast('任务已取消', 'success');
                this.refreshTaskList();
            } else {
                this.showToast(result.error || '取消失败', 'error');
            }
        } catch (error) {
            this.showToast('取消失败: ' + error.message, 'error');
        }
    }

    async retryTask(taskId) {
        try {
            const response = await fetch(`/api/tasks/${taskId}/retry`, {
                method: 'POST'
            });
            const result = await response.json();

            if (result.task_id) {
                this.showToast(`任务已重试，新任务ID: ${result.task_id}`, 'success');
                this.refreshTaskList();
                document.getElementById('taskDetail').style.display = 'none';
            } else {
                this.showToast(result.error || '重试失败', 'error');
            }
        } catch (error) {
            this.showToast('重试失败: ' + error.message, 'error');
        }
    }

    displayContoursOnMap(contoursData) {
        this.contoursLayer.clearLayers();

        Object.entries(contoursData).forEach(([stratum, data]) => {
            const color = this.generateStratumColor(stratum);

            data.contours.forEach(contour => {
                const coords = contour.coordinates.map(c => [c[1], c[0]]);

                if (contour.is_closed && coords.length > 3) {
                    const polygon = L.polygon(coords, {
                        color: color,
                        weight: 2,
                        fillColor: color,
                        fillOpacity: 0.2,
                        opacity: 0.8
                    });
                    polygon.bindPopup(`<strong>${stratum}</strong><br/>等值线值: ${contour.level.toFixed(2)} m`);
                    this.contoursLayer.addLayer(polygon);
                } else if (coords.length > 1) {
                    const line = L.polyline(coords, {
                        color: color,
                        weight: 2,
                        opacity: 0.8
                    });
                    line.bindPopup(`<strong>${stratum}</strong><br/>等值线值: ${contour.level.toFixed(2)} m`);
                    this.contoursLayer.addLayer(line);
                }
            });
        });

        this.showToast('等值线已加载到地图', 'success');
    }

    toggleHeatmap() {
        const btn = document.getElementById('toggleHeatmap');
        if (btn.classList.contains('active')) {
            this.generateHeatmap();
        } else {
            this.heatmapLayer.clearLayers();
        }
    }

    generateHeatmap() {
        if (!this.cleanedPoints.length && !this.currentPoints.length) {
            this.showToast('没有数据可生成热力图', 'error');
            document.getElementById('toggleHeatmap').classList.remove('active');
            return;
        }

        this.heatmapLayer.clearLayers();

        const points = this.cleanedPoints.length > 0 ? this.cleanedPoints : this.currentPoints;
        const thicknessValues = points.filter(p => p.thickness !== null && p.thickness !== undefined)
                                     .map(p => p.thickness);

        if (thicknessValues.length < 3) {
            this.showToast('厚度数据不足，无法生成热力图', 'error');
            document.getElementById('toggleHeatmap').classList.remove('active');
            return;
        }

        const minVal = Math.min(...thicknessValues);
        const maxVal = Math.max(...thicknessValues);

        points.forEach(point => {
            if (point.thickness === null || point.thickness === undefined) return;

            const normalized = (point.thickness - minVal) / (maxVal - minVal);
            const hue = (1 - normalized) * 240;
            const color = `hsl(${hue}, 80%, 50%)`;

            const radius = 8 + normalized * 15;

            const heatCircle = L.circle([point.y, point.x], {
                radius: radius,
                fillColor: color,
                color: color,
                weight: 0,
                fillOpacity: 0.6
            });

            heatCircle.bindPopup(`<strong>${point.id}</strong><br/>厚度: ${point.thickness.toFixed(2)} m`);
            this.heatmapLayer.addLayer(heatCircle);
        });

        this.showToast('热力图已生成', 'success');
    }

    toggleContours() {
        const btn = document.getElementById('toggleContours');
        if (btn.classList.contains('active')) {
            this.contoursLayer.addTo(this.map);
        } else {
            this.map.removeLayer(this.contoursLayer);
        }
    }

    clearMapLayers() {
        this.pointsLayer.clearLayers();
        this.contoursLayer.clearLayers();
        this.heatmapLayer.clearLayers();
        this.strataColors = {};
        this.updateLegend();
        document.getElementById('toggleHeatmap').classList.remove('active');
        document.getElementById('toggleContours').classList.remove('active');
        this.showToast('地图图层已清除', 'info');
    }

    showLoading(text = '处理中...') {
        document.getElementById('loadingText').textContent = text;
        document.getElementById('loadingOverlay').style.display = 'flex';
    }

    hideLoading() {
        document.getElementById('loadingOverlay').style.display = 'none';
    }

    showToast(message, type = 'info') {
        const toast = document.getElementById('toast');
        toast.textContent = message;
        toast.className = `toast ${type}`;
        toast.style.display = 'block';

        setTimeout(() => {
            toast.style.display = 'none';
        }, 3000);
    }
}

const app = new GeologicalComputingApp();
