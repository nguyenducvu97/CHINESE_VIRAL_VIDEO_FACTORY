/**
 * Chinese Viral Video Factory (CVVF) — Frontend Application
 * MVP v1.0 + Phase 4: Video Discovery, Selection, Download Queue, History & Vietsub + AI Dubbing
 */

document.addEventListener("DOMContentLoaded", () => {
  // Global State
  const state = {
    activeTab: "tab-search",
    searchResults: [],
    selectedKeys: new Set(),
    selectedHistoryKeys: new Set(),
    queueItems: [],
    historyItems: [],
    dubbingQueueItems: [],
    queuePollInterval: null,
    dubbingPollInterval: null,
  };

  // DOM Elements
  const tabs = document.querySelectorAll(".nav-tab");
  const tabContents = document.querySelectorAll(".tab-content");

  // Tab 1 (Search)
  const platformSelect = document.getElementById("search-platform");
  const keywordInput = document.getElementById("search-keyword");
  const categorySelect = document.getElementById("search-category");
  const orderSelect = document.getElementById("search-order");
  const limitSelect = document.getElementById("search-limit");
  const btnRunSearch = document.getElementById("btn-run-search");

  const selectionBar = document.getElementById("selection-bar");
  const btnSelectAll = document.getElementById("btn-select-all");
  const btnDeselectAll = document.getElementById("btn-deselect-all");
  const selectionStatusText = document.getElementById("selection-status-text");
  const btnDownloadSelected = document.getElementById("btn-download-selected");
  const btnDownloadCount = document.getElementById("btn-download-count");
  const selectSearchVoice = document.getElementById("select-search-voice");
  const selectSearchEngine = document.getElementById("select-search-engine");
  const cbSearchHardsub = document.getElementById("cb-search-hardsub");
  const cbSearchBoxMask = document.getElementById("cb-search-box-mask");
  const btnSearchBatchDubbing = document.getElementById("btn-search-batch-dubbing");
  const btnSearchDubbingCount = document.getElementById("btn-search-dubbing-count");

  const searchLoading = document.getElementById("search-loading");
  const searchEmpty = document.getElementById("search-empty");
  const videoResultsGrid = document.getElementById("video-results-grid");

  // Tab 2 (Download Queue)
  const queueTableBody = document.getElementById("queue-table-body");
  const queueEmpty = document.getElementById("queue-empty");
  const btnRefreshQueue = document.getElementById("btn-refresh-queue");
  const badgeQueueCount = document.getElementById("badge-queue-count");

  // Tab 3 (History & Dubbing Multi-Select)
  const historyTableBody = document.getElementById("history-table-body");
  const historyEmpty = document.getElementById("history-empty");
  const btnRefreshHistory = document.getElementById("btn-refresh-history");
  const btnOpenFolder = document.getElementById("btn-open-folder");
  const btnOpenFolderHistory = document.getElementById("btn-open-folder-history");
  const badgeHistoryCount = document.getElementById("badge-history-count");
  const historySummaryStats = document.getElementById("history-summary-stats");

  const btnHistorySelectAll = document.getElementById("btn-history-select-all");
  const btnHistoryDeselectAll = document.getElementById("btn-history-deselect-all");
  const thHistorySelectAll = document.getElementById("th-history-select-all");
  const historySelectionText = document.getElementById("history-selection-text");
  const selectVoice = document.getElementById("select-voice");
  const selectEngine = document.getElementById("select-engine");
  const cbHardsub = document.getElementById("cb-hardsub");
  const cbBoxMask = document.getElementById("cb-box-mask");
  const btnBatchDubbing = document.getElementById("btn-batch-dubbing");
  const btnDubbingCount = document.getElementById("btn-dubbing-count");

  // Tab 4 (Dubbing Queue & Progress)
  const dubbingTableBody = document.getElementById("dubbing-table-body");
  const dubbingEmpty = document.getElementById("dubbing-empty");
  const btnRefreshDubbingQueue = document.getElementById("btn-refresh-dubbing-queue");
  const btnOpenDubbed = document.getElementById("btn-open-dubbed");
  const btnOpenDubbedHistory = document.getElementById("btn-open-dubbed-history");
  const badgeDubbingCount = document.getElementById("badge-dubbing-count");

  // Video Preview Modal
  const videoModal = document.getElementById("video-modal");
  const modalTitle = document.getElementById("modal-title");
  const playerVideo = document.getElementById("player-video");
  const modalFileInfo = document.getElementById("modal-file-info");
  const modalDownloadSrt = document.getElementById("modal-download-srt");
  const modalDownloadVideo = document.getElementById("modal-download-video");
  const btnCloseModal = document.getElementById("btn-close-modal");

  const noticeBanner = document.getElementById("notice-banner");

  // Helper: Show banner notice
  function showNotice(message, type = "info", durationMs = 5000) {
    noticeBanner.className = `notice-banner ${type}`;
    noticeBanner.innerHTML = `<span>${message}</span><button onclick="this.parentElement.style.display='none'" style="background:none;border:none;color:inherit;font-weight:bold;cursor:pointer;">&times;</button>`;
    noticeBanner.style.display = "flex";
    if (durationMs > 0) {
      setTimeout(() => {
        noticeBanner.style.display = "none";
      }, durationMs);
    }
  }

  // Format numbers & strings
  function formatNumber(num) {
    if (num === null || num === undefined) return "N/A";
    if (num >= 1_000_000) return (num / 1_000_000).toFixed(1) + "M";
    if (num >= 10_000) return (num / 10_000).toFixed(1) + "万";
    if (num >= 1_000) return (num / 1_000).toFixed(1) + "K";
    return num.toLocaleString();
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "0 B";
    const k = 1024;
    const sizes = ["B", "KB", "MB", "GB"];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + " " + sizes[i];
  }

  function formatDuration(sec) {
    if (!sec) return "";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m.toString().padStart(2, "0")}:${s.toString().padStart(2, "0")}`;
  }

  function getStepDisplayName(step) {
    switch (step) {
      case "demuxing": return "1. Tách âm thanh (WAV)";
      case "transcribing": return "2. Nhận dạng lời thoại (Whisper ASR)";
      case "translating": return "3. Dịch sang tiếng Việt";
      case "tts_synthesizing": return "4. Tạo giọng đọc AI (Edge-TTS)";
      case "mixing": return "5. Trộn nhạc nền & Ducking";
      case "rendering": return "6. Dựng video cuối (FFmpeg)";
      case "done": return "Hoàn tất";
      case "error": return "Lỗi xử lý";
      default: return "Đang chờ";
    }
  }

  // Tab Switching
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      tabs.forEach((t) => t.classList.remove("active"));
      tabContents.forEach((c) => c.classList.remove("active"));

      tab.classList.add("active");
      const targetId = tab.dataset.tab;
      document.getElementById(targetId).classList.add("active");
      state.activeTab = targetId;

      if (targetId === "tab-queue") {
        fetchQueue();
      } else if (targetId === "tab-history") {
        fetchHistory();
      } else if (targetId === "tab-dubbing") {
        fetchDubbingQueue();
      }
    });
  });

  // Open OS Folders
  async function openDownloadsFolder() {
    try {
      const resp = await fetch("/api/open-downloads", { method: "POST" });
      const data = await resp.json();
      if (resp.ok) {
        showNotice(`📂 Đã mở thư mục Downloads: ${data.folder}`, "success", 4000);
      } else {
        showNotice(`Không thể mở thư mục: ${data.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi kết nối máy chủ: ${e.message}`, "error");
    }
  }

  async function openDubbedFolder() {
    try {
      const resp = await fetch("/api/open-dubbed", { method: "POST" });
      const data = await resp.json();
      if (resp.ok) {
        showNotice(`🎙️ Đã mở thư mục Vietsub/Dubbed: ${data.folder}`, "success", 4000);
      } else {
        showNotice(`Không thể mở thư mục: ${data.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi kết nối máy chủ: ${e.message}`, "error");
    }
  }

  btnOpenFolder.addEventListener("click", openDownloadsFolder);
  if (btnOpenFolderHistory) btnOpenFolderHistory.addEventListener("click", openDownloadsFolder);
  if (btnOpenDubbed) btnOpenDubbed.addEventListener("click", openDubbedFolder);
  if (btnOpenDubbedHistory) btnOpenDubbedHistory.addEventListener("click", openDubbedFolder);

  // =========================================================
  // TAB 1: SEARCH EXECUTION & RENDERING
  // =========================================================
  async function runSearch() {
    const platform = platformSelect.value;
    const keyword = keywordInput.value.trim();
    const category = categorySelect.value;
    const order = orderSelect.value;
    const limit = parseInt(limitSelect.value, 10);

    searchLoading.style.display = "block";
    searchEmpty.style.display = "none";
    videoResultsGrid.innerHTML = "";
    selectionBar.style.display = "none";
    state.selectedKeys.clear();

    try {
      const resp = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          platform: platform,
          keyword: keyword,
          category: category,
          order: order,
          page_size: limit,
          dry_run: false,
        }),
      });

      const data = await resp.json();
      searchLoading.style.display = "none";

      if (!data.platform_supported) {
        showNotice(data.notice || "Nền tảng chưa được hỗ trợ API chính thức", "error", 8000);
        searchEmpty.style.display = "block";
        return;
      }

      state.searchResults = data.videos || [];

      if (state.searchResults.length === 0) {
        searchEmpty.style.display = "block";
        if (data.duplicates_filtered > 0) {
          showNotice(`Đã tìm thấy video nhưng ${data.duplicates_filtered} video đã được tải về trước đó và được tự động ẩn theo yêu cầu khử trùng lặp.`, "info", 6000);
        }
        return;
      }

      selectionBar.style.display = "flex";
      renderVideoCards(state.searchResults);
      updateSelectionSummary();

      if (data.duplicates_filtered > 0) {
        showNotice(`Đã tự động loại bỏ ${data.duplicates_filtered} video đã tải thành công khỏi danh sách hiển thị.`, "info", 5000);
      }
    } catch (e) {
      searchLoading.style.display = "none";
      showNotice(`Lỗi tìm kiếm: ${e.message}`, "error");
    }
  }

  btnRunSearch.addEventListener("click", runSearch);
  keywordInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") runSearch();
  });

  function renderVideoCards(videos) {
    videoResultsGrid.innerHTML = "";

    videos.forEach((v) => {
      const isDownloaded = v.download_status === "DOWNLOADED";
      const card = document.createElement("div");
      card.className = `video-card ${isDownloaded ? "already-downloaded" : ""}`;
      card.dataset.key = v.dedup_key;

      const durationStr = formatDuration(v.duration_seconds);
      const viewsStr = formatNumber(v.metrics?.views);
      const likesStr = formatNumber(v.metrics?.likes);
      const commentsStr = formatNumber(v.metrics?.comments);
      const coverUrl = v.media_urls?.cover_url || "https://images.unsplash.com/photo-1536240478700-b869070f9279?w=600";
      const authorAvatar = v.author?.avatar_url || "https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?w=100";

      let scoringHtml = "";
      if (v.scored && v.scored.scoring_explanation && v.scored.scoring_explanation.length > 0) {
        scoringHtml = `<div class="viral-reason-box">🔥 ${v.scored.scoring_explanation[0]}</div>`;
      }

      let statusBadgeClass = "discovered";
      let statusText = "Chưa tải";
      if (v.download_status === "DOWNLOADED") {
        statusBadgeClass = "downloaded";
        statusText = "Đã tải về máy";
      } else if (v.download_status === "DOWNLOADING") {
        statusBadgeClass = "downloading";
        statusText = "Đang tải...";
      } else if (v.download_status === "QUEUED") {
        statusBadgeClass = "downloading";
        statusText = "Trong hàng đợi";
      } else if (v.download_status === "FAILED") {
        statusBadgeClass = "failed";
        statusText = "Tải thất bại";
      }

      card.innerHTML = `
        <div class="card-thumb-wrapper">
          <img src="${coverUrl}" alt="${v.title}" class="card-thumb" loading="lazy" onerror="this.src='https://images.unsplash.com/photo-1536240478700-b869070f9279?w=600'">
          ${isDownloaded ? "" : `<input type="checkbox" class="card-select-checkbox" data-key="${v.dedup_key}">`}
          ${durationStr ? `<span class="card-duration-badge">${durationStr}</span>` : ""}
          <span class="card-platform-badge">${v.source_platform}</span>
        </div>

        <div class="card-body">
          <div class="card-title" title="${v.title}">
            ${v.translated_title ? `<span style="color:#38bdf8;font-weight:700;">🇻🇳 ${v.translated_title}</span><div style="font-size:11px;color:var(--text-dim);margin-top:2px;font-weight:normal;">🇨🇳 ${v.title}</div>` : v.title}
          </div>

          <div class="card-author-row">
            <img src="${authorAvatar}" class="author-avatar" onerror="this.src='https://images.unsplash.com/photo-1535713875002-d1d0cf377fde?w=100'">
            <span class="author-name">${v.author?.name || "Kênh chính chủ"}</span>
          </div>

          <div class="card-metrics-grid">
            <span class="metric-pill">👁️ <strong>${viewsStr}</strong></span>
            <span class="metric-pill">❤️ <strong>${likesStr}</strong></span>
            <span class="metric-pill">💬 <strong>${commentsStr}</strong></span>
          </div>

          ${scoringHtml}

          <div class="card-footer">
            <span class="status-tag ${statusBadgeClass}">${statusText}</span>
            <div style="display:flex;gap:6px;align-items:center;">
              <button class="btn-sm btn-outline btn-card-dub" data-key="${v.dedup_key}" title="Tải & Vietsub + Lồng tiếng riêng video này">🎙️ Lồng tiếng</button>
              <a href="${v.canonical_url}" target="_blank" rel="noopener" class="link-original">Gốc ↗</a>
            </div>
          </div>
        </div>
      `;

      const checkbox = card.querySelector(".card-select-checkbox");
      if (checkbox) {
        checkbox.addEventListener("change", (e) => {
          if (e.target.checked) {
            state.selectedKeys.add(v.dedup_key);
            card.classList.add("selected");
          } else {
            state.selectedKeys.delete(v.dedup_key);
            card.classList.remove("selected");
          }
          updateSelectionSummary();
        });
      }

      const btnCardDub = card.querySelector(".btn-card-dub");
      if (btnCardDub) {
        btnCardDub.addEventListener("click", () => {
          triggerSearchDubbing([v]);
        });
      }

      videoResultsGrid.appendChild(card);
    });
  }

  function updateSelectionSummary() {
    const totalSelectable = state.searchResults.filter(
      (v) => v.download_status !== "DOWNLOADED"
    ).length;
    const selectedCount = state.selectedKeys.size;

    selectionStatusText.textContent = `Đã chọn: ${selectedCount} video | Sẵn sàng: ${totalSelectable} video`;
    btnDownloadCount.textContent = selectedCount;
    if (btnSearchDubbingCount) btnSearchDubbingCount.textContent = selectedCount;
    btnDownloadSelected.disabled = selectedCount === 0;
    if (btnSearchBatchDubbing) btnSearchBatchDubbing.disabled = selectedCount === 0;
  }

  btnSelectAll.addEventListener("click", () => {
    state.searchResults.forEach((v) => {
      if (v.download_status !== "DOWNLOADED") {
        state.selectedKeys.add(v.dedup_key);
      }
    });
    document.querySelectorAll(".card-select-checkbox").forEach((cb) => {
      cb.checked = true;
      cb.closest(".video-card")?.classList.add("selected");
    });
    updateSelectionSummary();
  });

  btnDeselectAll.addEventListener("click", () => {
    state.selectedKeys.clear();
    document.querySelectorAll(".card-select-checkbox").forEach((cb) => {
      cb.checked = false;
      cb.closest(".video-card")?.classList.remove("selected");
    });
    updateSelectionSummary();
  });

  // Enqueue Downloads
  btnDownloadSelected.addEventListener("click", async () => {
    if (state.selectedKeys.size === 0) return;

    const selectedItems = state.searchResults.filter((v) =>
      state.selectedKeys.has(v.dedup_key)
    );

    const enqueuePayload = {
      items: selectedItems.map((v) => ({
        dedup_key: v.dedup_key,
        title: v.title,
        platform: v.source_platform,
        item_id: v.source_item_id,
      })),
    };

    btnDownloadSelected.disabled = true;
    btnDownloadSelected.textContent = "⏳ Đang đưa vào hàng đợi...";

    try {
      const resp = await fetch("/api/download/enqueue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(enqueuePayload),
      });

      const res = await resp.json();
      if (resp.ok) {
        showNotice(`✅ Đã đưa ${res.enqueued} video vào hàng đợi tải xuống!`, "success", 4000);
        document.querySelector('.nav-tab[data-tab="tab-queue"]').click();
        startQueuePolling();
      } else {
        showNotice(`Lỗi đưa vào hàng đợi: ${res.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi mạng khi tải: ${e.message}`, "error");
    } finally {
      btnDownloadSelected.disabled = false;
      btnDownloadSelected.innerHTML = `<span>⬇️</span> CHỈ TẢI VỀ (<span id="btn-download-count">${state.selectedKeys.size}</span>)`;
    }
  });

  // Tải & Tự Động Vietsub + Lồng Tiếng (Search Tab)
  async function triggerSearchDubbing(itemsToDub) {
    if (!itemsToDub || itemsToDub.length === 0) return;

    const voiceId = selectSearchVoice ? selectSearchVoice.value : "vi-VN-HoaiMyNeural";
    const engineId = selectSearchEngine ? selectSearchEngine.value : "drama_ai";
    const hardsub = cbSearchHardsub ? cbSearchHardsub.checked : true;
    const subBgBox = cbSearchBoxMask ? cbSearchBoxMask.checked : true;

    if (btnSearchBatchDubbing) {
      btnSearchBatchDubbing.disabled = true;
      btnSearchBatchDubbing.innerHTML = `<span>⏳</span> Đang khởi chạy...`;
    }

    const enqueuePayload = {
      items: itemsToDub.map((v) => ({
        dedup_key: v.dedup_key,
        title: v.title,
        platform: v.source_platform,
        item_id: v.source_item_id,
      })),
      auto_dub: true,
      voice_id: voiceId,
      translation_engine: engineId,
      hardsub: hardsub,
      sub_bg_box: subBgBox,
    };

    try {
      const resp = await fetch("/api/download/enqueue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(enqueuePayload),
      });

      const res = await resp.json();
      if (resp.ok) {
        showNotice(`🎙️ Đã khởi chạy Tải & Vietsub + Lồng tiếng cho ${res.enqueued + res.skipped} video!`, "success", 5000);
        state.selectedKeys.clear();
        updateSelectionSummary();

        // Chuyển sang Tab 4 để theo dõi tiến trình
        document.querySelector('.nav-tab[data-tab="tab-dubbing"]').click();
        startDubbingPolling();
        startQueuePolling();
      } else {
        showNotice(`Lỗi khởi chạy: ${res.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi mạng: ${e.message}`, "error");
    } finally {
      if (btnSearchBatchDubbing) {
        btnSearchBatchDubbing.disabled = false;
        btnSearchBatchDubbing.innerHTML = `<span>🎙️</span> VIETSUB + LỒNG TIẾNG ĐÃ CHỌN (<span id="btn-search-dubbing-count">${state.selectedKeys.size}</span>)`;
      }
    }
  }

  if (btnSearchBatchDubbing) {
    btnSearchBatchDubbing.addEventListener("click", () => {
      const selectedItems = state.searchResults.filter((v) => state.selectedKeys.has(v.dedup_key));
      triggerSearchDubbing(selectedItems);
    });
  }

  // =========================================================
  // TAB 2: DOWNLOAD QUEUE MONITORING
  // =========================================================
  async function fetchQueue() {
    try {
      const resp = await fetch("/api/download/queue");
      const data = await resp.json();
      state.queueItems = data.queue || [];
      renderQueueTable(state.queueItems);
      badgeQueueCount.textContent = state.queueItems.filter(
        (t) => t.status === "DOWNLOADING" || t.status === "QUEUED"
      ).length;
    } catch (e) {
      console.error("Queue fetch error:", e);
    }
  }

  function renderQueueTable(tasks) {
    if (tasks.length === 0) {
      queueEmpty.style.display = "block";
      queueTableBody.innerHTML = "";
      return;
    }

    queueEmpty.style.display = "none";
    queueTableBody.innerHTML = "";

    tasks.forEach((t, idx) => {
      const row = document.createElement("tr");

      let statusBadge = `<span class="status-tag downloading">Đang chờ</span>`;
      if (t.status === "DOWNLOADING") {
        statusBadge = `<span class="status-tag downloading">Đang tải (${t.progress_percent}%)</span>`;
      } else if (t.status === "DOWNLOADED") {
        statusBadge = `<span class="status-tag downloaded">Hoàn thành</span>`;
      } else if (t.status === "FAILED") {
        statusBadge = `<span class="status-tag failed" title="${t.error_message}">Thất bại</span>`;
      }

      const retryBtn =
        t.status === "FAILED"
          ? `<button class="btn-sm btn-outline btn-retry" data-key="${t.dedup_key}">🔄 Thử lại</button>`
          : `<span style="color:var(--text-dim);font-size:11px;">--</span>`;

      row.innerHTML = `
        <td style="font-family:var(--font-mono);color:var(--text-dim);">${idx + 1}</td>
        <td>
          <div style="font-weight:600;color:#fff;">${t.translated_title ? `<span style="color:#38bdf8;font-weight:700;">🇻🇳 ${t.translated_title}</span>` : t.title}</div>
          ${t.translated_title ? `<div style="font-size:11px;color:var(--text-dim);">🇨🇳 ${t.title}</div>` : ''}
          <div style="font-size:11px;color:var(--text-dim);font-family:var(--font-mono);">${t.dedup_key}</div>
        </td>
        <td><span style="font-family:var(--font-mono);font-size:12px;">${t.platform}:${t.item_id}</span></td>
        <td>
          <div class="progress-container">
            <div class="progress-bar-bg">
              <div class="progress-bar-fill" style="width: ${t.progress_percent}%;"></div>
            </div>
            <div class="progress-meta">
              <span>${formatBytes(t.downloaded_bytes)} / ${t.total_bytes ? formatBytes(t.total_bytes) : "???"}</span>
              <span>${t.progress_percent}%</span>
            </div>
          </div>
        </td>
        <td style="font-family:var(--font-mono);font-size:12px;color:#38bdf8;">${t.speed_kb_s} KB/s</td>
        <td>${statusBadge}</td>
        <td>${retryBtn}</td>
      `;

      const btnRetry = row.querySelector(".btn-retry");
      if (btnRetry) {
        btnRetry.addEventListener("click", () => retryDownload(t.dedup_key));
      }

      queueTableBody.appendChild(row);
    });
  }

  async function retryDownload(dedupKey) {
    try {
      const resp = await fetch(`/api/download/retry/${encodeURIComponent(dedupKey)}`, {
        method: "POST",
      });
      const data = await resp.json();
      if (resp.ok) {
        showNotice(`🔄 Đã kích hoạt thử lại cho video: ${dedupKey}`, "info");
        fetchQueue();
      } else {
        showNotice(`Lỗi thử lại: ${data.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi mạng: ${e.message}`, "error");
    }
  }

  btnRefreshQueue.addEventListener("click", fetchQueue);

  function startQueuePolling() {
    if (state.queuePollInterval) clearInterval(state.queuePollInterval);
    fetchQueue();
    state.queuePollInterval = setInterval(fetchQueue, 2000);
  }

  // =========================================================
  // TAB 3: DOWNLOAD HISTORY & MULTI-SELECT VIETSUB + DUBBING
  // =========================================================
  async function fetchHistory() {
    try {
      const resp = await fetch("/api/download/history");
      const data = await resp.json();
      state.historyItems = data.history || [];
      renderHistoryTable(state.historyItems);
      badgeHistoryCount.textContent = data.stats?.downloaded || 0;
      historySummaryStats.textContent = `Đã tải: ${data.stats?.downloaded || 0} video | Thất bại: ${data.stats?.failed || 0} | File bị mất: ${data.stats?.file_missing || 0}`;
      updateHistorySelectionSummary();
    } catch (e) {
      console.error("History fetch error:", e);
    }
  }

  function updateHistorySelectionSummary() {
    const count = state.selectedHistoryKeys.size;
    historySelectionText.textContent = `Đã chọn: ${count} video`;
    btnDubbingCount.textContent = count;
    btnBatchDubbing.disabled = count === 0;

    // Sync header checkbox
    const totalSelectable = state.historyItems.filter((i) => i.file_exists_on_disk).length;
    thHistorySelectAll.checked = totalSelectable > 0 && count === totalSelectable;
  }

  function renderHistoryTable(items) {
    if (items.length === 0) {
      historyEmpty.style.display = "block";
      historyTableBody.innerHTML = "";
      return;
    }

    historyEmpty.style.display = "none";
    historyTableBody.innerHTML = "";

    items.forEach((item) => {
      const row = document.createElement("tr");
      const thumbUrl = item.thumbnail_url || "https://images.unsplash.com/photo-1536240478700-b869070f9279?w=200";
      const sizeStr = formatBytes(item.file_size);
      const durationStr = formatDuration(item.duration_seconds);
      const isSelected = state.selectedHistoryKeys.has(item.dedup_key);

      const diskStatus = item.file_exists_on_disk
        ? `<span class="status-tag downloaded">🟢 File tồn tại</span>`
        : `<span class="status-tag failed">🔴 Mất file</span>`;

      // Dubbing Status Badge
      let dubStatusBadge = `<span class="status-tag discovered">Chưa xử lý</span>`;
      if (item.process_status === "COMPLETED") {
        dubStatusBadge = `<span class="status-tag downloaded" style="background:#065f46;border-color:#10b981;">✅ Đã hoàn tất</span>`;
      } else if (item.process_status === "PROCESSING") {
        const stepName = getStepDisplayName(item.process_step);
        dubStatusBadge = `<span class="status-tag processing">⏳ ${item.process_progress}% (${item.process_step})</span>`;
      } else if (item.process_status === "QUEUED") {
        dubStatusBadge = `<span class="status-tag processing">⏳ Trong hàng đợi</span>`;
      } else if (item.process_status === "FAILED") {
        dubStatusBadge = `<span class="status-tag failed" title="${item.process_error || ''}">❌ Lỗi</span>`;
      }

      // Action Buttons
      let actionBtns = ``;
      if (item.process_status === "COMPLETED" && item.dubbed_video_path) {
        const videoBasename = item.dubbed_video_path.split(/[\\/]/).pop();
        const srtBasename = item.vietsub_srt_path ? item.vietsub_srt_path.split(/[\\/]/).pop() : null;
        const displayTitle = item.translated_title || item.original_title;
        actionBtns = `
          <button class="btn-sm btn-purple btn-preview" data-title="${encodeURIComponent(displayTitle)}" data-video="${videoBasename}" data-srt="${srtBasename || ''}">🎬 Xem video</button>
          ${srtBasename ? `<a href="/api/dubbing/file/${encodeURIComponent(srtBasename)}" download class="btn-sm btn-outline" style="text-decoration:none;">📄 SRT</a>` : ""}
        `;
      } else if (item.file_exists_on_disk && item.process_status !== "PROCESSING" && item.process_status !== "QUEUED") {
        actionBtns = `
          <button class="btn-sm btn-outline btn-single-dub" data-key="${item.dedup_key}">🎙️ Vietsub + Lồng tiếng</button>
        `;
      } else if (item.process_status === "PROCESSING" || item.process_status === "QUEUED") {
        actionBtns = `<span style="font-size:12px;color:#c084fc;">Đang xử lý...</span>`;
      } else {
        actionBtns = `<span style="font-size:12px;color:var(--text-dim);">--</span>`;
      }

      row.innerHTML = `
        <td>
          ${item.file_exists_on_disk ? `<input type="checkbox" class="history-select-cb" data-key="${item.dedup_key}" ${isSelected ? "checked" : ""}>` : `<span style="color:var(--text-dim);">-</span>`}
        </td>
        <td><img src="${thumbUrl}" class="table-thumb" loading="lazy" onerror="this.src='https://images.unsplash.com/photo-1536240478700-b869070f9279?w=200'"></td>
        <td>
          <div style="font-weight:600;font-size:14px;line-height:1.4;">
            ${item.translated_title ? `<span style="color:#38bdf8;font-weight:700;">🇻🇳 ${item.translated_title}</span>` : `<span style="color:#fff;">${item.original_title}</span>`}
          </div>
          ${item.translated_title ? `<div style="font-size:11px;color:var(--text-dim);margin-top:2px;">🇨🇳 ${item.original_title}</div>` : ''}
          <div style="font-size:11px;color:var(--text-dim);font-family:var(--font-mono);margin-top:2px;">${item.downloaded_file_path || "Chưa có đường dẫn"}</div>
        </td>
        <td style="font-family:var(--font-mono);font-size:12px;">${durationStr || "--"}</td>
        <td style="font-family:var(--font-mono);font-size:12px;color:#38bdf8;">${sizeStr}</td>
        <td>${diskStatus}</td>
        <td>${dubStatusBadge}</td>
        <td>
          <div style="display:flex;gap:6px;align-items:center;">
            ${actionBtns}
          </div>
        </td>
      `;

      // Checkbox listener
      const cb = row.querySelector(".history-select-cb");
      if (cb) {
        cb.addEventListener("change", (e) => {
          if (e.target.checked) {
            state.selectedHistoryKeys.add(item.dedup_key);
          } else {
            state.selectedHistoryKeys.delete(item.dedup_key);
          }
          updateHistorySelectionSummary();
        });
      }

      // Single dub trigger
      const btnSingleDub = row.querySelector(".btn-single-dub");
      if (btnSingleDub) {
        btnSingleDub.addEventListener("click", () => {
          triggerDubbingBatch([item.dedup_key]);
        });
      }

      // Preview Video modal trigger
      const btnPreview = row.querySelector(".btn-preview");
      if (btnPreview) {
        btnPreview.addEventListener("click", () => {
          const title = decodeURIComponent(btnPreview.dataset.title);
          const videoName = btnPreview.dataset.video;
          const srtName = btnPreview.dataset.srt;
          openVideoPlayerModal(title, videoName, srtName);
        });
      }

      historyTableBody.appendChild(row);
    });
  }

  // Multi-select history buttons
  btnHistorySelectAll.addEventListener("click", () => {
    state.historyItems.forEach((item) => {
      if (item.file_exists_on_disk) {
        state.selectedHistoryKeys.add(item.dedup_key);
      }
    });
    document.querySelectorAll(".history-select-cb").forEach((cb) => (cb.checked = true));
    updateHistorySelectionSummary();
  });

  btnHistoryDeselectAll.addEventListener("click", () => {
    state.selectedHistoryKeys.clear();
    document.querySelectorAll(".history-select-cb").forEach((cb) => (cb.checked = false));
    updateHistorySelectionSummary();
  });

  thHistorySelectAll.addEventListener("change", (e) => {
    if (e.target.checked) {
      btnHistorySelectAll.click();
    } else {
      btnHistoryDeselectAll.click();
    }
  });

  btnRefreshHistory.addEventListener("click", fetchHistory);

  const btnTranslateTitles = document.getElementById("btn-translate-titles");
  if (btnTranslateTitles) {
    btnTranslateTitles.addEventListener("click", async () => {
      btnTranslateTitles.disabled = true;
      btnTranslateTitles.textContent = "⏳ Đang dịch toàn bộ tiêu đề...";
      try {
        const resp = await fetch("/api/catalog/translate-titles?force=true", { method: "POST" });
        const data = await resp.json();
        showNotice(`🇻🇳 ${data.message}`, "success", 4000);
        fetchHistory();
      } catch (e) {
        showNotice(`Lỗi dịch tiêu đề: ${e.message}`, "error");
      } finally {
        btnTranslateTitles.disabled = false;
        btnTranslateTitles.innerHTML = "🇻🇳 Dịch tiêu đề tiếng Việt";
      }
    });
  }

  // Trigger batch dubbing
  async function triggerDubbingBatch(dedupKeys) {
    if (!dedupKeys || dedupKeys.length === 0) return;

    const voiceId = selectVoice ? selectVoice.value : "vi-VN-HoaiMyNeural";
    const engineId = selectEngine ? selectEngine.value : "drama_ai";
    const hardsub = cbHardsub ? cbHardsub.checked : true;
    const subBgBox = cbBoxMask ? cbBoxMask.checked : true;

    btnBatchDubbing.disabled = true;
    btnBatchDubbing.textContent = "⏳ Đang khởi chạy Vietsub & Lồng tiếng...";

    try {
      const resp = await fetch("/api/dubbing/enqueue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dedup_keys: dedupKeys,
          voice_id: voiceId,
          translation_engine: engineId,
          hardsub: hardsub,
          sub_bg_box: subBgBox,
          ducking_volume: 0.20,
        }),
      });

      const res = await resp.json();
      if (resp.ok) {
        showNotice(`🎙️ Đã đưa ${res.enqueued_count} video vào hàng đợi Vietsub & Lồng tiếng AI!`, "success", 4000);
        state.selectedHistoryKeys.clear();
        updateHistorySelectionSummary();

        // Switch to Dubbing tab
        document.querySelector('.nav-tab[data-tab="tab-dubbing"]').click();
        startDubbingPolling();
      } else {
        showNotice(`Lỗi đưa vào hàng đợi: ${res.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi mạng: ${e.message}`, "error");
    } finally {
      btnBatchDubbing.disabled = false;
      btnBatchDubbing.innerHTML = `<span>🎙️</span> VIETSUB + LỒNG TIẾNG ĐÃ CHỌN (<span id="btn-dubbing-count">${state.selectedHistoryKeys.size}</span>)`;
    }
  }

  btnBatchDubbing.addEventListener("click", () => {
    triggerDubbingBatch(Array.from(state.selectedHistoryKeys));
  });

  // =========================================================
  // TAB 4: VIETSUB & DUBBING QUEUE MONITORING
  // =========================================================
  async function fetchDubbingQueue() {
    try {
      const resp = await fetch("/api/dubbing/queue");
      const data = await resp.json();
      state.dubbingQueueItems = data.queue || [];
      renderDubbingTable(state.dubbingQueueItems);

      const activeCount = state.dubbingQueueItems.filter(
        (i) => i.status === "PROCESSING" || i.status === "QUEUED"
      ).length;
      badgeDubbingCount.textContent = activeCount;
    } catch (e) {
      console.error("Dubbing queue error:", e);
    }
  }

  function renderDubbingTable(tasks) {
    if (tasks.length === 0) {
      dubbingEmpty.style.display = "block";
      dubbingTableBody.innerHTML = "";
      return;
    }

    dubbingEmpty.style.display = "none";
    dubbingTableBody.innerHTML = "";

    tasks.forEach((t, idx) => {
      const row = document.createElement("tr");

      const voiceLabel = t.voice_id.includes("Nam") ? "Nam Minh (Nam)" : "Hoài My (Nữ)";
      const stepName = getStepDisplayName(t.step);

      const engineBadge = (t.translation_engine === "pyvideotrans")
        ? `<span class="status-tag" style="background:#0f172a;color:#38bdf8;border:1px solid #0284c7;">🚀 PyVideoTrans</span>`
        : (t.translation_engine === "microsoft")
          ? `<span class="status-tag" style="background:#042f2e;color:#2dd4bf;border:1px solid #0f766e;">🌐 MS Edge</span>`
          : (t.translation_engine === "google")
            ? `<span class="status-tag" style="background:#1e293b;color:#94a3b8;border:1px solid #475569;">📄 Google</span>`
            : `<span class="status-tag" style="background:#311042;color:#f472b6;border:1px solid #db2777;">🎬 AI Phim</span>`;

      let statusBadge = `<span class="status-tag processing">Đang chờ</span>`;
      if (t.status === "PROCESSING") {
        statusBadge = `<span class="status-tag processing">⏳ Đang xử lý</span>`;
      } else if (t.status === "COMPLETED") {
        statusBadge = `<span class="status-tag downloaded">✅ Hoàn tất</span>`;
      } else if (t.status === "FAILED") {
        statusBadge = `<span class="status-tag failed" title="${t.error_message || ''}">❌ Thất bại</span>`;
      }

      // Result Actions
      let resultCol = ``;
      if (t.status === "COMPLETED" && t.dubbed_video_path) {
        const videoBasename = t.dubbed_video_path.split(/[\\/]/).pop();
        const srtBasename = t.srt_path ? t.srt_path.split(/[\\/]/).pop() : null;
        resultCol = `
          <button class="btn-sm btn-purple btn-preview" data-title="${encodeURIComponent(t.title)}" data-video="${videoBasename}" data-srt="${srtBasename || ''}">🎬 Xem video</button>
          ${srtBasename ? `<a href="/api/dubbing/file/${encodeURIComponent(srtBasename)}" download class="btn-sm btn-outline" style="text-decoration:none;">📄 SRT</a>` : ""}
        `;
      } else if (t.status === "FAILED") {
        resultCol = `
          <div style="display:flex;flex-direction:column;gap:4px;">
            <span style="font-size:11px;color:var(--accent-rose);">${t.error_message ? t.error_message.slice(0, 45) + '...' : 'Lỗi'}</span>
            <button class="btn-sm btn-outline btn-retry-dub" data-key="${t.dedup_key}" style="padding:3px 8px;font-size:11px;">🔄 Thử lại</button>
          </div>
        `;
      } else {
        resultCol = `<span style="font-size:12px;color:var(--text-dim);font-family:var(--font-mono);">Đang chạy pipeline...</span>`;
      }

      row.innerHTML = `
        <td style="font-family:var(--font-mono);color:var(--text-dim);">${idx + 1}</td>
        <td>
          <div style="font-weight:600;color:#fff;">${t.translated_title ? `<span style="color:#38bdf8;font-weight:700;">🇻🇳 ${t.translated_title}</span>` : t.title}</div>
          ${t.translated_title ? `<div style="font-size:11px;color:var(--text-dim);">🇨🇳 ${t.title}</div>` : ''}
          <div style="font-size:11px;color:var(--text-dim);font-family:var(--font-mono);">${t.dedup_key}</div>
        </td>
        <td><span class="status-tag" style="background:#1e1b4b;color:#c084fc;border:1px solid #4338ca;">${voiceLabel}</span></td>
        <td>${engineBadge}</td>
        <td>
          <div class="progress-container">
            <div class="progress-bar-bg">
              <div class="progress-bar-fill" style="width: ${t.progress}%; background: linear-gradient(90deg, #7c3aed, #c084fc);"></div>
            </div>
            <div class="progress-meta">
              <span style="color:#c084fc;font-weight:600;">${stepName}</span>
              <span>${t.progress}%</span>
            </div>
          </div>
        </td>
        <td>${statusBadge}</td>
        <td>
          <div style="display:flex;gap:6px;align-items:center;">
            ${resultCol}
          </div>
        </td>
      `;

      const btnPreview = row.querySelector(".btn-preview");
      if (btnPreview) {
        btnPreview.addEventListener("click", () => {
          const title = decodeURIComponent(btnPreview.dataset.title);
          const videoName = btnPreview.dataset.video;
          const srtName = btnPreview.dataset.srt;
          openVideoPlayerModal(title, videoName, srtName);
        });
      }

      const btnRetryDub = row.querySelector(".btn-retry-dub");
      if (btnRetryDub) {
        btnRetryDub.addEventListener("click", async () => {
          const key = btnRetryDub.dataset.key;
          const engine = selectEngine ? selectEngine.value : "drama_ai";
          const subBgBox = cbBoxMask ? cbBoxMask.checked : true;
          try {
            const resp = await fetch(`/api/dubbing/retry/${encodeURIComponent(key)}?translation_engine=${encodeURIComponent(engine)}&sub_bg_box=${subBgBox}`, { method: "POST" });
            if (resp.ok) {
              showNotice("🔄 Đang thử lại Vietsub + Lồng tiếng...", "info");
              fetchDubbingQueue();
            } else {
              const err = await resp.json();
              showNotice(`Lỗi: ${err.detail}`, "error");
            }
          } catch (e) {
            showNotice(`Lỗi mạng: ${e.message}`, "error");
          }
        });
      }

      dubbingTableBody.appendChild(row);
    });
  }

  btnRefreshDubbingQueue.addEventListener("click", fetchDubbingQueue);

  function startDubbingPolling() {
    if (state.dubbingPollInterval) clearInterval(state.dubbingPollInterval);
    fetchDubbingQueue();
    state.dubbingPollInterval = setInterval(() => {
      fetchDubbingQueue();
      // Also sync history table in background if on History tab
      if (state.activeTab === "tab-history") {
        fetchHistory();
      }
    }, 2500);
  }

  // =========================================================
  // MODAL VIDEO PLAYER
  // =========================================================
  function openVideoPlayerModal(title, videoBasename, srtBasename) {
    modalTitle.textContent = title;
    modalFileInfo.textContent = `File: ${videoBasename}`;
    playerVideo.src = `/api/dubbing/file/${encodeURIComponent(videoBasename)}`;

    modalDownloadVideo.href = `/api/dubbing/file/${encodeURIComponent(videoBasename)}`;
    modalDownloadVideo.download = videoBasename;

    if (srtBasename) {
      modalDownloadSrt.style.display = "inline-flex";
      modalDownloadSrt.href = `/api/dubbing/file/${encodeURIComponent(srtBasename)}`;
      modalDownloadSrt.download = srtBasename;
    } else {
      modalDownloadSrt.style.display = "none";
    }

    videoModal.style.display = "flex";
    playerVideo.play().catch(() => { });
  }

  function closeVideoPlayerModal() {
    playerVideo.pause();
    playerVideo.src = "";
    videoModal.style.display = "none";
  }

  btnCloseModal.addEventListener("click", closeVideoPlayerModal);
  videoModal.addEventListener("click", (e) => {
    if (e.target === videoModal) closeVideoPlayerModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && videoModal.style.display === "flex") {
      closeVideoPlayerModal();
    }
  });

  // =========================================================
  // INITIAL LOADS
  // =========================================================
  fetchQueue();
  fetchHistory();
  fetchDubbingQueue();
  runSearch();
  startDubbingPolling();
});
