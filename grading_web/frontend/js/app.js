/**
 * 主应用逻辑
 */

// ── 全局状态 ──
const state = {
    currentStep: 1,
    selectedSubject: null,
    selectedStudent: null,
    selectedImages: [],      // [{subject, folder, filename, question_number, question_type}]
    selectedModels: [],      // ["Claude-Sonnet-4.6", ...]
    provider: 'openrouter',
    apiKeys: {},
    customPrompt: null,
    taskId: null,
    extractionResults: [],
    comparisonResults: [],
};

// ── 初始化 ──
document.addEventListener('DOMContentLoaded', async () => {
    loadKeys();
    await loadSubjects();
    await loadModelCards();
});

// ══════════════════════════════
//  步骤导航
// ══════════════════════════════

function goToStep(n) {
    state.currentStep = n;
    document.querySelectorAll('.step').forEach(el => {
        const s = parseInt(el.dataset.step);
        el.classList.toggle('active', s === n);
        el.classList.toggle('done', s < n);
    });
    document.querySelectorAll('.step-content').forEach(el => {
        el.classList.toggle('active', el.id === `step-${n}`);
    });
    document.getElementById('btn-prev').disabled = n === 1;
    document.getElementById('btn-next').textContent = n === 5 ? '完成' : '下一步';

    // 进入 Step 3 时加载提示词
    if (n === 3) initPromptStep();
}

function nextStep() {
    if (state.currentStep < 5) goToStep(state.currentStep + 1);
}
function prevStep() {
    if (state.currentStep > 1) goToStep(state.currentStep - 1);
}

// ══════════════════════════════
//  Step 1: 图片选择
// ══════════════════════════════

async function loadSubjects() {
    try {
        const subjects = await API.getSubjects();
        const container = document.getElementById('subject-list');
        container.innerHTML = subjects.map(s =>
            `<div class="tag" onclick="selectSubject('${s}')">${s}</div>`
        ).join('');
    } catch (e) {
        console.error('加载科目失败:', e);
    }
}

async function selectSubject(subject) {
    state.selectedSubject = subject;
    state.selectedStudent = null;
    document.querySelectorAll('#subject-list .tag').forEach(el => {
        el.classList.toggle('active', el.textContent === subject);
    });
    // 加载学生列表
    const students = await API.getStudents(subject);
    const container = document.getElementById('student-list');
    container.innerHTML = students.map(s => `
        <div class="student-card" onclick="selectStudent('${subject}', '${s.folder}')">
            <div class="name">${s.name}</div>
            <div class="sid">${s.student_id}</div>
        </div>
    `).join('');
    document.getElementById('image-grid').innerHTML = '';
}

async function selectStudent(subject, folder) {
    state.selectedStudent = { subject, folder };
    document.querySelectorAll('.student-card').forEach(el => {
        el.classList.toggle('active', el.querySelector('.name').textContent ===
            folder.split('_')[1]);
    });
    // 加载图片
    const images = await API.getImages(subject, folder);
    const grid = document.getElementById('image-grid');
    grid.innerHTML = images.map(img => {
        const url = API.imageUrl(subject, folder, img.filename);
        const isSelected = state.selectedImages.some(
            s => s.folder === folder && s.filename === img.filename
        );
        return `
            <div class="image-item ${isSelected ? 'selected' : ''}"
                 onclick="toggleImage(event, '${subject}', '${folder}', '${img.filename}', '${img.question_number}', '${img.question_type}')"
                 ondblclick="previewImage('${url}')">
                <div class="check">&#10003;</div>
                <img src="${url}" alt="${img.filename}" loading="lazy">
                <div class="image-label">
                    <span>${img.question_number}</span>
                    <span>${img.question_type === 'objective' ? '客观' : '主观'}</span>
                </div>
            </div>
        `;
    }).join('');
}

function toggleImage(event, subject, folder, filename, qn, qt) {
    event.stopPropagation();
    const idx = state.selectedImages.findIndex(
        s => s.folder === folder && s.filename === filename
    );
    if (idx >= 0) {
        state.selectedImages.splice(idx, 1);
    } else {
        state.selectedImages.push({ subject, folder, filename, question_number: qn, question_type: qt });
    }
    // 更新 UI
    const items = document.querySelectorAll('.image-item');
    items.forEach(el => {
        const img = el.querySelector('img');
        const src = img.getAttribute('src');
        const isSelected = state.selectedImages.some(s => src.includes(encodeURIComponent(s.filename)));
        el.classList.toggle('selected', isSelected);
    });
    updateSelectionCount();
}

function selectAllImages() {
    if (!state.selectedStudent) return;
    const grid = document.getElementById('image-grid');
    grid.querySelectorAll('.image-item:not(.selected)').forEach(el => el.click());
}

function clearSelection() {
    state.selectedImages = [];
    document.querySelectorAll('.image-item').forEach(el => el.classList.remove('selected'));
    updateSelectionCount();
}

function updateSelectionCount() {
    document.getElementById('selection-count').textContent = `已选 ${state.selectedImages.length} 张图片`;
}

// ══════════════════════════════
//  Step 2: 模型选择
// ══════════════════════════════

async function loadModelCards() {
    try {
        const models = await API.getModels();
        const container = document.getElementById('model-cards');
        container.innerHTML = models.map(m => `
            <div class="model-card" onclick="toggleModel('${m.name}', this)">
                <div class="model-check"></div>
                <div class="model-name">${m.name}</div>
                <div class="model-price">
                    输入: $${m.input_price}/1M tokens | 输出: $${m.output_price}/1M tokens
                </div>
                <div class="model-price" style="margin-top:4px;">
                    接口类型: ${m.native_api_type}
                </div>
            </div>
        `).join('');
    } catch (e) {
        console.error('加载模型失败:', e);
    }
}

function toggleModel(name, el) {
    const idx = state.selectedModels.indexOf(name);
    if (idx >= 0) {
        state.selectedModels.splice(idx, 1);
        el.classList.remove('selected');
    } else {
        state.selectedModels.push(name);
        el.classList.add('selected');
    }
}

// ══════════════════════════════
//  Step 3: 提取答案
// ══════════════════════════════

async function initPromptStep() {
    const select = document.getElementById('prompt-subject');
    // 获取已选图片中涉及的科目
    const subjects = [...new Set(state.selectedImages.map(i => i.subject))];
    if (subjects.length === 0) {
        const allSubjects = await API.getSubjects();
        subjects.push(...allSubjects);
    }
    select.innerHTML = subjects.map(s => `<option value="${s}">${s}</option>`).join('');
    await loadPrompt();
}

async function loadPrompt() {
    const subject = document.getElementById('prompt-subject').value;
    if (!subject) return;
    const data = await API.getPrompt(subject);
    document.getElementById('prompt-editor').value = data.merged;
    state.customPrompt = null;
}

function resetPrompt() {
    loadPrompt();
}

async function startExtraction() {
    if (state.selectedImages.length === 0) {
        alert('请先选择图片');
        return;
    }
    if (state.selectedModels.length === 0) {
        alert('请先选择模型');
        return;
    }

    const promptText = document.getElementById('prompt-editor').value;
    const req = {
        images: state.selectedImages.map(i => ({
            subject: i.subject,
            folder: i.folder,
            filename: i.filename,
            question_number: i.question_number,
        })),
        models: state.selectedModels,
        provider: state.provider,
        custom_prompt: promptText,
        api_keys: state.apiKeys,
    };

    document.getElementById('btn-extract').disabled = true;
    document.getElementById('progress-area').classList.remove('hidden');
    document.getElementById('extract-results').innerHTML = '';

    try {
        const { task_id, total } = await API.startExtraction(req);
        state.taskId = task_id;
        await pollTask(task_id, total);
    } catch (e) {
        alert('提取失败: ' + e.message);
    }
    document.getElementById('btn-extract').disabled = false;
}

async function pollTask(taskId, total) {
    while (true) {
        await sleep(1000);
        const status = await API.getTaskStatus(taskId);
        const pct = total > 0 ? (status.completed / total * 100) : 0;
        document.getElementById('progress-fill').style.width = pct + '%';
        document.getElementById('progress-text').textContent =
            `${status.completed} / ${total}` + (status.errors > 0 ? ` (${status.errors} 错误)` : '');

        if (status.status === 'done') {
            const results = await API.getTaskResults(taskId);
            state.extractionResults = results.results;
            renderExtractionResults(results.results);
            break;
        }
    }
}

function renderExtractionResults(results) {
    const container = document.getElementById('extract-results');
    container.innerHTML = results.map(r => `
        <div class="result-item ${r.error ? 'error' : ''}">
            <div class="result-header">
                <span>
                    <span class="model-tag">${r.model_name}</span>
                    ${r.subject} / ${r.question_number}
                </span>
                <span class="result-meta">
                    ${r.elapsed_seconds}s | $${r.cost_usd.toFixed(4)} | ${r.input_tokens + r.output_tokens} tokens
                </span>
            </div>
            ${r.error
                ? `<div class="result-text" style="color:var(--error)">${r.error}</div>`
                : `<div class="result-text">${escapeHtml(r.extracted_text || '(空)')}</div>`
            }
        </div>
    `).join('');
}

// ══════════════════════════════
//  Step 4: 对比结果
// ══════════════════════════════

async function runComparison() {
    if (state.extractionResults.length === 0) {
        alert('请先完成提取');
        return;
    }

    // 按 subject+folder 分组对比
    const groups = {};
    for (const r of state.extractionResults) {
        const key = `${r.subject}|||${r.folder}`;
        if (!groups[key]) groups[key] = [];
        groups[key].push(r);
    }

    state.comparisonResults = [];
    for (const [key, results] of Object.entries(groups)) {
        const [subject, folder] = key.split('|||');
        const comp = await API.compare({ subject, folder, extraction_results: results });
        comp._subject = subject;
        comp._folder = folder;
        state.comparisonResults.push(comp);
    }

    renderComparisons();
}

function renderComparisons() {
    const container = document.getElementById('comparison-results');
    let html = '';

    for (const comp of state.comparisonResults) {
        html += `<h3 style="margin-top:16px">${comp._subject} / ${comp._folder}</h3>`;

        for (const c of (comp.comparisons || [])) {
            if (c.question_type === 'objective') {
                html += renderObjectiveComparison(c);
            } else {
                html += renderSubjectiveComparison(c);
            }
        }

        // 统计
        if (comp.stats) {
            html += '<div style="margin-top:12px"><strong>统计：</strong></div>';
            html += '<table class="comparison-table"><tr><th>模型</th><th>提取准确率</th><th>平均耗时</th><th>平均成本</th></tr>';
            for (const [mn, s] of Object.entries(comp.stats)) {
                const acc = s.extraction_accuracy != null ? (s.extraction_accuracy * 100).toFixed(1) + '%' : '-';
                html += `<tr><td>${mn}</td><td>${acc}</td><td>${s.avg_time}s</td><td>$${s.avg_cost.toFixed(4)}</td></tr>`;
            }
            html += '</table>';
        }
    }
    container.innerHTML = html;
}

function renderObjectiveComparison(c) {
    const models = new Set();
    for (const item of c.items || []) {
        Object.keys(item.model_answers || {}).forEach(m => models.add(m));
    }
    const modelList = [...models];

    let html = `<h4 style="margin-top:12px">第${c.question_number}题（选择题）</h4>`;
    html += '<table class="comparison-table">';
    html += `<tr><th>小题</th><th>教师标注</th><th>正确答案</th>${modelList.map(m => `<th>${m}</th>`).join('')}</tr>`;

    for (const item of c.items || []) {
        html += `<tr><td>${item.sub_question}</td><td>${item.teacher_answer}</td><td>${item.correct_answer}</td>`;
        for (const m of modelList) {
            const ans = item.model_answers[m] || '-';
            const matched = item.model_matches[m];
            html += `<td class="${matched ? 'match' : 'mismatch'}">${ans}</td>`;
        }
        html += '</tr>';
    }
    html += '</table>';
    return html;
}

function renderSubjectiveComparison(c) {
    let html = `<h4 style="margin-top:12px">第${c.question_number}题（主观题）</h4>`;
    html += `<div class="hint">教师标注: ${escapeHtml((c.teacher_text || '').substring(0, 100))}...</div>`;

    for (const [mn, diff] of Object.entries(c.model_diffs || {})) {
        const sim = diff.similarity;
        const simClass = sim >= 0.8 ? 'sim-high' : sim >= 0.5 ? 'sim-mid' : 'sim-low';
        html += `<div class="diff-view">`;
        html += `<h4>${mn} <span class="similarity-badge ${simClass}">${(sim * 100).toFixed(1)}% 相似</span></h4>`;
        html += '<div class="diff-text">';
        for (const op of diff.diff || []) {
            if (op.type === 'equal') {
                html += escapeHtml(op.text_a);
            } else if (op.type === 'insert') {
                html += `<span class="diff-insert">${escapeHtml(op.text_b)}</span>`;
            } else if (op.type === 'delete') {
                html += `<span class="diff-delete">${escapeHtml(op.text_a)}</span>`;
            } else if (op.type === 'replace') {
                html += `<span class="diff-delete">${escapeHtml(op.text_a)}</span>`;
                html += `<span class="diff-insert">${escapeHtml(op.text_b)}</span>`;
            }
        }
        html += '</div></div>';
    }
    return html;
}

// ══════════════════════════════
//  Step 5: 报告
// ══════════════════════════════

let chartInstances = [];

async function generateReport() {
    if (state.comparisonResults.length === 0 && state.extractionResults.length === 0) {
        alert('请先完成提取和对比');
        return;
    }

    // 如果没有对比结果，先自动对比
    if (state.comparisonResults.length === 0) {
        await runComparison();
    }

    const report = await API.generateReport({
        comparisons: state.comparisonResults,
        extraction_results: state.extractionResults,
    });

    // 销毁旧图表
    chartInstances.forEach(c => c.destroy());
    chartInstances = [];

    renderCharts(report);
    renderReportTable(report);
}

function renderCharts(report) {
    const container = document.getElementById('report-charts');
    const colors = ['#4F46E5', '#10B981', '#F59E0B', '#EF4444', '#8B5CF6', '#EC4899'];

    container.innerHTML = `
        <div class="chart-card"><h4>提取准确率</h4><canvas id="chart-accuracy"></canvas></div>
        <div class="chart-card"><h4>平均响应时间</h4><canvas id="chart-time"></canvas></div>
        <div class="chart-card"><h4>总成本</h4><canvas id="chart-cost"></canvas></div>
        <div class="chart-card"><h4>分科目准确率</h4><canvas id="chart-radar"></canvas></div>
    `;

    // 准确率柱状图
    const ch = report.charts;
    chartInstances.push(new Chart(document.getElementById('chart-accuracy'), {
        type: 'bar',
        data: {
            labels: ch.accuracy_bar.labels,
            datasets: [{
                label: '提取准确率',
                data: ch.accuracy_bar.datasets[0].data.map(v => v * 100),
                backgroundColor: colors,
            }]
        },
        options: { scales: { y: { beginAtZero: true, max: 100, title: { display: true, text: '%' } } } }
    }));

    // 时间柱状图
    chartInstances.push(new Chart(document.getElementById('chart-time'), {
        type: 'bar',
        data: {
            labels: ch.time_bar.labels,
            datasets: [{
                label: '平均耗时 (s)',
                data: ch.time_bar.datasets[0].data,
                backgroundColor: colors,
            }]
        },
        options: { scales: { y: { beginAtZero: true, title: { display: true, text: '秒' } } } }
    }));

    // 成本柱状图
    chartInstances.push(new Chart(document.getElementById('chart-cost'), {
        type: 'bar',
        data: {
            labels: ch.cost_bar.labels,
            datasets: [{
                label: '总成本 (USD)',
                data: ch.cost_bar.datasets[0].data,
                backgroundColor: colors,
            }]
        },
        options: { scales: { y: { beginAtZero: true, title: { display: true, text: 'USD' } } } }
    }));

    // 雷达图
    if (ch.subject_radar.labels.length > 0) {
        chartInstances.push(new Chart(document.getElementById('chart-radar'), {
            type: 'radar',
            data: {
                labels: ch.subject_radar.labels,
                datasets: ch.subject_radar.datasets.map((ds, i) => ({
                    label: ds.label,
                    data: ds.data.map(v => v * 100),
                    borderColor: colors[i % colors.length],
                    backgroundColor: colors[i % colors.length] + '22',
                }))
            },
            options: { scales: { r: { beginAtZero: true, max: 100 } } }
        }));
    }
}

function renderReportTable(report) {
    const container = document.getElementById('report-table');
    const models = report.models;

    let html = '<table>';
    html += `<tr><th>指标</th>${models.map(m => `<th>${m}</th>`).join('')}</tr>`;

    const rows = [
        ['提取准确率', m => {
            const v = report.overall[m]?.extraction_accuracy;
            return v != null ? (v * 100).toFixed(1) + '%' : '-';
        }],
        ['主观题相似度', m => {
            const v = report.overall[m]?.subjective_similarity;
            return v != null ? (v * 100).toFixed(1) + '%' : '-';
        }],
        ['总成本 (USD)', m => '$' + (report.overall[m]?.total_cost || 0).toFixed(4)],
        ['平均耗时 (s)', m => (report.overall[m]?.avg_time || 0).toFixed(2) + 's'],
        ['调用次数', m => report.overall[m]?.total_calls || 0],
        ['错误次数', m => report.overall[m]?.errors || 0],
    ];

    for (const [label, fn] of rows) {
        html += `<tr><td><strong>${label}</strong></td>${models.map(m => `<td>${fn(m)}</td>`).join('')}</tr>`;
    }
    html += '</table>';
    container.innerHTML = html;
}

// ══════════════════════════════
//  设置面板 & API Key 管理
// ══════════════════════════════

function toggleSettings() {
    document.getElementById('settings-panel').classList.toggle('hidden');
}

function onProviderChange() {
    const provider = document.getElementById('api-provider').value;
    state.provider = provider;
    document.getElementById('key-openrouter').classList.toggle('hidden', provider !== 'openrouter');
    document.getElementById('keys-native').classList.toggle('hidden', provider !== 'native');
}

function saveKeys() {
    const provider = document.getElementById('api-provider').value;
    state.provider = provider;
    state.apiKeys = {
        openrouter: document.getElementById('key-openrouter-input').value,
        anthropic: document.getElementById('key-anthropic').value,
        google: document.getElementById('key-google').value,
        dashscope: document.getElementById('key-dashscope').value,
        zhipu: document.getElementById('key-zhipu').value,
    };
    localStorage.setItem('grading_api_keys', JSON.stringify(state.apiKeys));
    localStorage.setItem('grading_provider', provider);
    toggleSettings();
}

function loadKeys() {
    try {
        const keys = JSON.parse(localStorage.getItem('grading_api_keys') || '{}');
        const provider = localStorage.getItem('grading_provider') || 'openrouter';
        state.apiKeys = keys;
        state.provider = provider;
        document.getElementById('api-provider').value = provider;
        document.getElementById('key-openrouter-input').value = keys.openrouter || '';
        document.getElementById('key-anthropic').value = keys.anthropic || '';
        document.getElementById('key-google').value = keys.google || '';
        document.getElementById('key-dashscope').value = keys.dashscope || '';
        document.getElementById('key-zhipu').value = keys.zhipu || '';
        onProviderChange();
    } catch (e) {}
}

// ══════════════════════════════
//  工具函数
// ══════════════════════════════

function previewImage(url) {
    document.getElementById('modal-img').src = url;
    document.getElementById('image-modal').classList.remove('hidden');
}
function closeModal() {
    document.getElementById('image-modal').classList.add('hidden');
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function sleep(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}
