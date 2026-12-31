let progressInterval = null;
let wasRunning = false;
let currentTab = 'global';
let allNews = [];
let weeklyBriefings = [];
let fpInstance = null;
let availableDates = [];
let savedScrollY = 0;

function getTodayStr() {
    const today = new Date();
    const yyyy = today.getFullYear();
    const mm = String(today.getMonth() + 1).padStart(2, '0');
    const dd = String(today.getDate()).padStart(2, '0');
    return `${yyyy}-${mm}-${dd}`;
}

function startProgressPolling() {
    if (progressInterval) clearInterval(progressInterval);
    checkProgress();
    progressInterval = setInterval(checkProgress, 1000);
}

async function checkProgress() {
    try {
        const res = await fetch(`/api/progress?t=${new Date().getTime()}`);
        const data = await res.json();
        updateProgressUI(data);
    } catch (e) {
        console.error("Progress polling error:", e);
    }
}

function updateProgressUI(data) {
    const container = document.getElementById('progressContainer');
    const msgEl = document.getElementById('progressMessage');
    const timeEl = document.getElementById('progressTime');
    const barEl = document.getElementById('progressBar');
    const pctEl = document.getElementById('progressPercent');

    if (data.is_running) {
        wasRunning = true;
        if (container) container.style.display = 'block';
        if (msgEl) msgEl.textContent = data.message || '뉴스를 수집하고 있습니다...';

        if (timeEl) {
            if (data.time_remaining > 0) {
                const mins = Math.floor(data.time_remaining / 60);
                const secs = data.time_remaining % 60;
                const timeStr = mins > 0 ? `약 ${mins}분 ${secs}초` : `약 ${secs}초`;
                timeEl.textContent = `남은 시간: ${timeStr}`;
            } else {
                timeEl.textContent = '마무리 중...';
            }
        }

        const pct = Math.min(100, Math.max(0, data.percent || 0));
        if (barEl) barEl.style.width = `${pct}%`;
        if (pctEl) pctEl.textContent = `${pct}%`;
    } else {
        if (wasRunning) {
            wasRunning = false;
            if (barEl) barEl.style.width = '100%';
            if (pctEl) pctEl.textContent = '100%';
            if (msgEl) msgEl.textContent = '수집 완료! 화면을 새로고침합니다...';
            if (timeEl) timeEl.textContent = '완료';

            setTimeout(() => {
                if (container) container.style.display = 'none';
                if (currentTab === 'global' || currentTab === 'korea') {
                    const dp = document.getElementById('datePicker');
                    if (dp && dp.value) {
                        loadAvailableDates(currentTab).then(() => fetchNews(dp.value, currentTab));
                    }
                }
            }, 3000);
        } else {
            if (container) container.style.display = 'none';
        }
    }
}

async function loadAvailableDates(region) {
    availableDates = [];
    try {
        const resp = await fetch(`/api/available-dates?region=${region}&t=${new Date().getTime()}`);
        const data = await resp.json();
        if (data.status === 'success') {
            availableDates = data.data || [];
        }
    } catch (e) {
        console.error("Failed to fetch available dates", e);
    }
    if (fpInstance) {
        fpInstance.redraw();
    }
}

function switchTab(tabName) {
    currentTab = tabName;
    closeDetail();

    document.querySelectorAll('#mainTabs .tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.tab === tabName);
    });

    const datePicker = document.getElementById('datePicker');
    const newsGrid = document.getElementById('newsGrid');
    const weeklySection = document.getElementById('weeklySection');

    if (tabName === 'weekly') {
        if (datePicker) datePicker.style.display = 'none';
        if (newsGrid) newsGrid.style.display = 'none';
        if (weeklySection) weeklySection.style.display = 'block';
        fetchWeeklyBriefings();
    } else {
        if (datePicker) datePicker.style.display = 'inline-block';
        if (weeklySection) weeklySection.style.display = 'none';
        if (newsGrid) newsGrid.style.display = 'flex';
        const selectedDate = (datePicker && datePicker.value) ? datePicker.value : getTodayStr();
        loadAvailableDates(tabName).then(() => fetchNews(selectedDate, tabName));
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    const datePicker = document.getElementById('datePicker');
    const todayStr = getTodayStr();

    await loadAvailableDates('global');

    fpInstance = flatpickr(datePicker, {
        defaultDate: todayStr,
        onChange: function(selectedDates, dateStr) {
            if (currentTab === 'global' || currentTab === 'korea') {
                fetchNews(dateStr, currentTab);
            }
        },
        onDayCreate: function(dObj, dStr, fp, dayElem) {
            const dateObj = dayElem.dateObj;
            const y = dateObj.getFullYear();
            const m = String(dateObj.getMonth() + 1).padStart(2, '0');
            const d = String(dateObj.getDate()).padStart(2, '0');
            const cellDateStr = `${y}-${m}-${d}`;
            if (availableDates.includes(cellDateStr)) {
                dayElem.classList.add('has-news');
            }
        }
    });

    document.querySelectorAll('#mainTabs .tab-btn').forEach(btn => {
        btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    });

    fetchNews(todayStr, 'global');
    startProgressPolling();

    const triggerBtn = document.getElementById('triggerBtn');
    if (triggerBtn) {
        triggerBtn.addEventListener('click', () => {
            if (confirm('글로벌·국내 뉴스를 강제로 수집하시겠습니까? (Gemini API 호출 발생)')) {
                triggerPipeline();
            }
        });
    }

    const triggerWeeklyBtn = document.getElementById('triggerWeeklyBtn');
    if (triggerWeeklyBtn) {
        triggerWeeklyBtn.addEventListener('click', () => {
            if (confirm('최근 7일 치 주간 브리핑을 지금 생성하시겠습니까?')) {
                triggerWeeklyBriefing();
            }
        });
    }

    const weeklySelect = document.getElementById('weeklySelect');
    if (weeklySelect) {
        weeklySelect.addEventListener('change', (e) => {
            renderWeeklyBriefing(Number(e.target.value));
        });
    }

    document.getElementById('backBtn').addEventListener('click', closeDetail);
    document.querySelector('.logo').addEventListener('click', () => {
        const todayNow = getTodayStr();
        if (fpInstance) fpInstance.setDate(todayNow);
        window.scrollTo({ top: 0, behavior: 'smooth' });
        switchTab('global');
    });

    const urlParams = new URLSearchParams(window.location.search);
    if (urlParams.get('admin') === '1') {
        if (triggerBtn) triggerBtn.style.display = 'inline-block';
        if (triggerWeeklyBtn) triggerWeeklyBtn.style.display = 'inline-block';
    }
});

async function fetchNews(date, region = 'global') {
    const grid = document.getElementById('newsGrid');
    grid.innerHTML = '<div class="loading">뉴스를 불러오는 중입니다...</div>';

    try {
        const response = await fetch(`/api/news?date=${date}&region=${region}&t=${new Date().getTime()}`);
        const data = await response.json();

        if (data.status === 'success') {
            allNews = data.data || [];
            renderNews();
        } else {
            throw new Error('Failed to fetch data');
        }
    } catch (error) {
        grid.innerHTML = `<div class="empty-state">뉴스 데이터를 불러오는데 실패했습니다.<br>${error.message}</div>`;
        console.error(error);
    }
}

async function triggerPipeline() {
    try {
        await fetch('/api/trigger?region=all', { method: 'POST' });
        alert('백그라운드에서 글로벌·국내 뉴스 수집이 시작되었습니다.');
    } catch (error) {
        alert('업데이트 시작 실패!');
    }
}

async function triggerWeeklyBriefing() {
    try {
        await fetch('/api/trigger-weekly', { method: 'POST' });
        alert('주간 브리핑 생성이 백그라운드에서 시작되었습니다. 약 30초 후 새로고침해 주세요.');
    } catch (error) {
        alert('주간 브리핑 생성 요청 실패!');
    }
}

function renderNews() {
    const grid = document.getElementById('newsGrid');
    grid.innerHTML = '';

    if (allNews.length === 0) {
        grid.innerHTML = '<div class="empty-state">해당 날짜의 뉴스가 없습니다.</div>';
        return;
    }

    allNews.forEach((news, index) => {
        const card = document.createElement('div');
        card.className = 'news-card';
        card.onclick = () => openModal(news);

        let displayDate = news.published_date || '';
        if (displayDate) {
            const dateObj = new Date(displayDate);
            if (!isNaN(dateObj)) {
                const hours = String(dateObj.getHours()).padStart(2, '0');
                const minutes = String(dateObj.getMinutes()).padStart(2, '0');
                displayDate = `${hours}:${minutes}`;
            }
        }

        card.innerHTML = `
            <h3 class="card-title">
                ${index + 1}. ${escapeHtml(news.translated_title || news.original_title)}
                <span class="title-date">${escapeHtml(displayDate)}</span>
            </h3>
        `;

        grid.appendChild(card);
    });
}

async function fetchWeeklyBriefings() {
    const container = document.getElementById('weeklyContent');
    const select = document.getElementById('weeklySelect');
    container.innerHTML = '<div class="loading">주간 브리핑을 불러오는 중입니다...</div>';

    try {
        const resp = await fetch(`/api/weekly-briefings?t=${new Date().getTime()}`);
        const data = await resp.json();
        if (data.status === 'success') {
            weeklyBriefings = data.data || [];
            if (weeklyBriefings.length === 0) {
                if (select) select.innerHTML = '<option>아직 생성된 브리핑 없음</option>';
                container.innerHTML = '<div class="empty-state">아직 생성된 주간 브리핑이 없습니다.<br>매주 일요일 밤 9시에 자동 생성됩니다.</div>';
                return;
            }
            if (select) {
                select.innerHTML = weeklyBriefings.map((b, idx) =>
                    `<option value="${idx}">${b.week_start} ~ ${b.week_end} 주간 브리핑</option>`
                ).join('');
            }
            renderWeeklyBriefing(0);
        }
    } catch (e) {
        container.innerHTML = `<div class="empty-state">주간 브리핑을 불러오는데 실패했습니다.<br>${e.message}</div>`;
    }
}

function escapeHtml(str) {
    return String(str || '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;');
}

function renderSimpleMarkdown(md) {
    const lines = escapeHtml(md).split('\n');
    let html = '';
    let inList = false;

    for (let raw of lines) {
        let line = raw.trim();
        line = line.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

        if (line.startsWith('### ')) {
            if (inList) { html += '</ul>'; inList = false; }
            html += `<h3>${line.substring(4)}</h3>`;
        } else if (line.startsWith('## ')) {
            if (inList) { html += '</ul>'; inList = false; }
            html += `<h3>${line.substring(3)}</h3>`;
        } else if (line.startsWith('- ') || line.startsWith('* ')) {
            if (!inList) { html += '<ul>'; inList = true; }
            html += `<li>${line.substring(2)}</li>`;
        } else if (line === '') {
            if (inList) { html += '</ul>'; inList = false; }
        } else {
            if (inList) { html += '</ul>'; inList = false; }
            html += `<p>${line}</p>`;
        }
    }
    if (inList) html += '</ul>';
    return html;
}

function renderWeeklyBriefing(idx) {
    const container = document.getElementById('weeklyContent');
    const b = weeklyBriefings[idx];
    if (!b) return;

    container.innerHTML = `
        <div class="weekly-card">
            <div class="weekly-card-header">
                <div class="weekly-card-title">🌍 글로벌 주간 브리핑</div>
                <div class="weekly-card-period">${escapeHtml(b.week_start)} ~ ${escapeHtml(b.week_end)}</div>
            </div>
            <div class="weekly-body">${renderSimpleMarkdown(b.global_summary)}</div>
        </div>
        <div class="weekly-card">
            <div class="weekly-card-header">
                <div class="weekly-card-title">🇰🇷 국내 주간 브리핑</div>
                <div class="weekly-card-period">${escapeHtml(b.week_start)} ~ ${escapeHtml(b.week_end)}</div>
            </div>
            <div class="weekly-body">${renderSimpleMarkdown(b.korea_summary)}</div>
        </div>
    `;
}

function openModal(news) {
    savedScrollY = window.scrollY;

    document.getElementById('newsGrid').style.display = 'none';
    const detail = document.getElementById('newsDetail');

    document.getElementById('detailTitle').textContent = news.translated_title || news.original_title;

    let summaryText = news.summary || '요약이 없습니다.';
    let sourceText = '';
    const sourceIndex = summaryText.lastIndexOf('출처:');
    if (sourceIndex !== -1) {
        sourceText = summaryText.substring(sourceIndex);
        summaryText = summaryText.substring(0, sourceIndex).trim();
    }

    document.getElementById('detailSummary').textContent = summaryText;

    const sourceEl = document.getElementById('detailSource');
    if (sourceEl) {
        sourceEl.textContent = sourceText;
        sourceEl.style.display = sourceText ? 'block' : 'none';
    }

    document.getElementById('detailLink').href = news.original_url;

    detail.style.display = 'block';
    window.scrollTo(0, 0);
}

function closeDetail() {
    const detail = document.getElementById('newsDetail');
    if (detail) detail.style.display = 'none';
    if (currentTab === 'global' || currentTab === 'korea') {
        document.getElementById('newsGrid').style.display = 'flex';
        window.scrollTo(0, savedScrollY);
    }
}
