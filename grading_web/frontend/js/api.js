/**
 * 后端 API 调用封装
 */
const API = {
    base: '',

    async get(path) {
        const resp = await fetch(this.base + path);
        if (!resp.ok) throw new Error(`GET ${path} failed: ${resp.status}`);
        return resp.json();
    },

    async post(path, data) {
        const resp = await fetch(this.base + path, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        });
        if (!resp.ok) throw new Error(`POST ${path} failed: ${resp.status}`);
        return resp.json();
    },

    // ── 数据浏览 ──
    getSubjects() { return this.get('/api/data/subjects'); },
    getStudents(subject) { return this.get(`/api/data/subjects/${encodeURIComponent(subject)}/students`); },
    getImages(subject, folder) { return this.get(`/api/data/students/${encodeURIComponent(subject)}/${encodeURIComponent(folder)}/images`); },
    getGrading(subject, folder) { return this.get(`/api/data/students/${encodeURIComponent(subject)}/${encodeURIComponent(folder)}/grading`); },
    imageUrl(subject, folder, filename) {
        return `/api/data/image/${encodeURIComponent(subject)}/${encodeURIComponent(folder)}/${encodeURIComponent(filename)}`;
    },

    // ── 模型 ──
    getModels() { return this.get('/api/models/'); },

    // ── 提示词 ──
    getPrompt(subject) { return this.get(`/api/prompts/${encodeURIComponent(subject)}`); },
    getPromptList() { return this.get('/api/prompts/list'); },

    // ── 提取 ──
    startExtraction(data) { return this.post('/api/extract/', data); },
    getTaskStatus(taskId) { return this.get(`/api/extract/tasks/${taskId}`); },
    getTaskResults(taskId) { return this.get(`/api/extract/results/${taskId}`); },

    // ── 对比 & 报告 ──
    compare(data) { return this.post('/api/compare', data); },
    generateReport(data) { return this.post('/api/report', data); },
};
