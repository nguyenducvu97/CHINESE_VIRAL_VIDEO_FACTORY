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
  const btnSearchVietsubOnly = document.getElementById("btn-search-vietsub-only");
  const btnSearchVietsubCount = document.getElementById("btn-search-vietsub-count");
  const btnSearchDubOnly = document.getElementById("btn-search-dub-only");
  const btnSearchDubCount = document.getElementById("btn-search-dub-count");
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
  const btnBatchVietsubOnly = document.getElementById("btn-batch-vietsub-only");
  const btnVietsubOnlyCount = document.getElementById("btn-vietsub-only-count");
  const btnBatchDubOnly = document.getElementById("btn-batch-dub-only");
  const btnDubOnlyCount = document.getElementById("btn-dub-only-count");
  const btnBatchDubbing = document.getElementById("btn-batch-dubbing");
  const btnDubbingCount = document.getElementById("btn-dubbing-count");
  const btnDeleteSelected = document.getElementById("btn-delete-selected");
  const deleteSelectedCount = document.getElementById("delete-selected-count");
  const btnClearHistory = document.getElementById("btn-clear-history");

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

  // Delete Confirmation Modal
  const deleteModal = document.getElementById("delete-modal");
  const deleteModalTitle = document.getElementById("delete-modal-title");
  const deleteModalMessage = document.getElementById("delete-modal-message");
  const cbDeleteDiskFiles = document.getElementById("cb-delete-disk-files");
  const btnConfirmDelete = document.getElementById("btn-confirm-delete");
  const btnCancelDelete = document.getElementById("btn-cancel-delete");
  const btnCloseDeleteModal = document.getElementById("btn-close-delete-modal");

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
    const durationSelect = document.getElementById("search-duration");
    const maxDurationVal = durationSelect ? parseInt(durationSelect.value, 10) : 10;
    const maxDurationMinutes = maxDurationVal > 0 ? maxDurationVal : null;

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
          max_duration_minutes: maxDurationMinutes,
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

      if (data.duplicates_filtered > 0 || (data.resolved_query && data.resolved_query !== keyword)) {
        const parts = [];
        if (data.resolved_query && data.resolved_query !== keyword) {
          parts.push(`🔎 Tự động dịch từ khóa sang tiếng Trung: "${data.resolved_query}"`);
        }
        if (data.duplicates_filtered > 0) {
          parts.push(`🚫 Đã ẩn ${data.duplicates_filtered} video đã tải / đã Vietsub`);
        }
        showNotice(parts.join("  •  "), "info", 5500);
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

  document.querySelectorAll(".quick-search-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      if (chip.dataset.kw !== undefined) keywordInput.value = chip.dataset.kw;
      if (chip.dataset.cat !== undefined) categorySelect.value = chip.dataset.cat;
      if (chip.dataset.order !== undefined) orderSelect.value = chip.dataset.order;
      runSearch();
    });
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
          ${v.is_series ? `<span class="card-duration-badge" style="left:8px;right:auto;background:rgba(124,58,237,0.92);">📺 Nhiều tập</span>` : ""}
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
    if (btnSearchVietsubCount) btnSearchVietsubCount.textContent = selectedCount;
    if (btnSearchDubCount) btnSearchDubCount.textContent = selectedCount;
    if (btnSearchDubbingCount) btnSearchDubbingCount.textContent = selectedCount;

    btnDownloadSelected.disabled = selectedCount === 0;
    if (btnSearchVietsubOnly) btnSearchVietsubOnly.disabled = selectedCount === 0;
    if (btnSearchDubOnly) btnSearchDubOnly.disabled = selectedCount === 0;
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
        translated_title: v.translated_title || "",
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

  // Tải & Tự Động Vietsub / Thuyết Minh (Search Tab)
  async function triggerSearchDubbing(itemsToDub, dubMode = "both") {
    if (!itemsToDub || itemsToDub.length === 0) return;

    const voiceId = selectSearchVoice ? selectSearchVoice.value : "vi-VN-HoaiMyNeural";
    const engineId = selectSearchEngine ? selectSearchEngine.value : "drama_ai";
    const hardsub = cbSearchHardsub ? cbSearchHardsub.checked : true;
    const subBgBox = cbSearchBoxMask ? cbSearchBoxMask.checked : true;

    const modeLabels = {
      vietsub_only: "Chỉ Vietsub",
      dub_only: "Chỉ Thuyết minh",
      both: "Vietsub + Thuyết minh",
    };
    const modeName = modeLabels[dubMode] || "Vietsub + Thuyết minh";

    const enqueuePayload = {
      items: itemsToDub.map((v) => ({
        dedup_key: v.dedup_key,
        title: v.title,
        translated_title: v.translated_title || "",
        platform: v.source_platform,
        item_id: v.source_item_id,
      })),
      auto_dub: true,
      voice_id: voiceId,
      translation_engine: engineId,
      dub_mode: dubMode,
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
        showNotice(`🚀 Đã khởi chạy Tải & [${modeName}] cho ${res.enqueued + res.skipped} video!`, "success", 5000);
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
    }
  }

  if (btnSearchVietsubOnly) {
    btnSearchVietsubOnly.addEventListener("click", () => {
      const selectedItems = state.searchResults.filter((v) => state.selectedKeys.has(v.dedup_key));
      triggerSearchDubbing(selectedItems, "vietsub_only");
    });
  }

  if (btnSearchDubOnly) {
    btnSearchDubOnly.addEventListener("click", () => {
      const selectedItems = state.searchResults.filter((v) => state.selectedKeys.has(v.dedup_key));
      triggerSearchDubbing(selectedItems, "dub_only");
    });
  }

  if (btnSearchBatchDubbing) {
    btnSearchBatchDubbing.addEventListener("click", () => {
      const selectedItems = state.searchResults.filter((v) => state.selectedKeys.has(v.dedup_key));
      triggerSearchDubbing(selectedItems, "both");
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
    if (btnVietsubOnlyCount) btnVietsubOnlyCount.textContent = count;
    if (btnDubOnlyCount) btnDubOnlyCount.textContent = count;
    if (btnDubbingCount) btnDubbingCount.textContent = count;
    if (deleteSelectedCount) deleteSelectedCount.textContent = count;

    if (btnBatchVietsubOnly) btnBatchVietsubOnly.disabled = count === 0;
    if (btnBatchDubOnly) btnBatchDubOnly.disabled = count === 0;
    if (btnBatchDubbing) btnBatchDubbing.disabled = count === 0;
    if (btnDeleteSelected) btnDeleteSelected.disabled = count === 0;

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
      const displayTitle = item.translated_title || item.original_title;
      const deleteBtn = item.process_status === "PROCESSING"
        ? ''
        : `<button class="btn-sm btn-delete-single" data-key="${item.dedup_key}" data-title="${encodeURIComponent(displayTitle)}" style="background:#450a0a;color:#f87171;border:1px solid #b91c1c;padding:4px 8px;font-size:11px;" title="Xoá video này khỏi danh sách và ổ đĩa">🗑️ Xoá</button>`;

      let actionBtns = ``;
      if (item.process_status === "COMPLETED" && item.dubbed_video_path) {
        const videoBasename = item.dubbed_video_path.split(/[\\/]/).pop();
        const srtBasename = item.vietsub_srt_path ? item.vietsub_srt_path.split(/[\\/]/).pop() : null;
        actionBtns = `
          <button class="btn-sm btn-purple btn-preview" data-title="${encodeURIComponent(displayTitle)}" data-video="${videoBasename}" data-srt="${srtBasename || ''}">🎬 Xem video</button>
          ${srtBasename ? `<a href="/api/dubbing/file/${encodeURIComponent(srtBasename)}" download class="btn-sm btn-outline" style="text-decoration:none;">📄 SRT</a>` : ""}
          <div style="display:inline-flex;gap:3px;margin-left:4px;" title="Chạy lại với chế độ khác">
            <button class="btn-sm btn-outline btn-row-action" data-mode="vietsub_only" data-key="${item.dedup_key}" title="Chạy lại: Chỉ Vietsub" style="padding:2px 6px;font-size:11px;">📝</button>
            <button class="btn-sm btn-outline btn-row-action" data-mode="dub_only" data-key="${item.dedup_key}" title="Chạy lại: Chỉ Thuyết minh" style="padding:2px 6px;font-size:11px;">🎙️</button>
            <button class="btn-sm btn-outline btn-row-action" data-mode="both" data-key="${item.dedup_key}" title="Chạy lại: Cả hai" style="padding:2px 6px;font-size:11px;">🎬</button>
          </div>
          ${deleteBtn}
        `;
      } else if (item.file_exists_on_disk && item.process_status !== "PROCESSING" && item.process_status !== "QUEUED") {
        actionBtns = `
          <button class="btn-sm btn-cyan btn-row-action" data-mode="vietsub_only" data-key="${item.dedup_key}" title="Chỉ tạo phụ đề Vietsub che chữ (giữ âm thanh gốc)" style="padding:4px 8px;font-size:11px;">📝 Vietsub</button>
          <button class="btn-sm btn-indigo btn-row-action" data-mode="dub_only" data-key="${item.dedup_key}" title="Chỉ thuyết minh AI (giọng gốc tự động hạ xuống 15%)" style="padding:4px 8px;font-size:11px;">🎙️ Thuyết minh</button>
          <button class="btn-sm btn-purple btn-row-action" data-mode="both" data-key="${item.dedup_key}" title="Trọn gói cả Vietsub che chữ + Thuyết minh AI" style="padding:4px 8px;font-size:11px;">🎬 Cả hai</button>
          ${deleteBtn}
        `;
      } else if (item.process_status === "PROCESSING" || item.process_status === "QUEUED") {
        actionBtns = `<span style="font-size:12px;color:#c084fc;">⏳ Đang xử lý...</span>`;
      } else {
        actionBtns = `${deleteBtn}`;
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
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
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

      // Single row action triggers
      row.querySelectorAll(".btn-row-action").forEach((btn) => {
        btn.addEventListener("click", () => {
          const mode = btn.dataset.mode || "both";
          const key = btn.dataset.key;
          triggerDubbingBatch([key], mode);
        });
      });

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

      // Single Video Delete trigger
      const btnDeleteSingle = row.querySelector(".btn-delete-single");
      if (btnDeleteSingle) {
        btnDeleteSingle.addEventListener("click", () => {
          const key = btnDeleteSingle.dataset.key;
          const title = decodeURIComponent(btnDeleteSingle.dataset.title);
          openDeleteModal({
            type: "single",
            keys: [key],
            title: title,
          });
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

  // Batch Delete Selected videos
  if (btnDeleteSelected) {
    btnDeleteSelected.addEventListener("click", () => {
      if (state.selectedHistoryKeys.size === 0) return;
      openDeleteModal({
        type: "batch",
        keys: Array.from(state.selectedHistoryKeys),
        count: state.selectedHistoryKeys.size,
      });
    });
  }

  // Clear All History
  if (btnClearHistory) {
    btnClearHistory.addEventListener("click", () => {
      openDeleteModal({
        type: "all",
      });
    });
  }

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
  async function triggerDubbingBatch(dedupKeys, dubMode = "both") {
    if (!dedupKeys || dedupKeys.length === 0) return;

    const voiceId = selectVoice ? selectVoice.value : "vi-VN-HoaiMyNeural";
    const engineId = selectEngine ? selectEngine.value : "drama_ai";
    const hardsub = cbHardsub ? cbHardsub.checked : true;
    const subBgBox = cbBoxMask ? cbBoxMask.checked : true;

    const modeLabels = {
      vietsub_only: "Chỉ Vietsub",
      dub_only: "Chỉ Thuyết minh",
      both: "Vietsub + Thuyết minh",
    };
    const modeName = modeLabels[dubMode] || "Vietsub + Thuyết minh";

    try {
      const resp = await fetch("/api/dubbing/enqueue", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          dedup_keys: dedupKeys,
          voice_id: voiceId,
          translation_engine: engineId,
          dub_mode: dubMode,
          hardsub: hardsub,
          sub_bg_box: subBgBox,
          ducking_volume: 0.15,
        }),
      });

      const res = await resp.json();
      if (resp.ok) {
        showNotice(`🚀 Đã đưa ${res.enqueued_count} video vào hàng đợi [${modeName}]!`, "success", 4000);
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
    }
  }

  if (btnBatchVietsubOnly) {
    btnBatchVietsubOnly.addEventListener("click", () => {
      triggerDubbingBatch(Array.from(state.selectedHistoryKeys), "vietsub_only");
    });
  }

  if (btnBatchDubOnly) {
    btnBatchDubOnly.addEventListener("click", () => {
      triggerDubbingBatch(Array.from(state.selectedHistoryKeys), "dub_only");
    });
  }

  if (btnBatchDubbing) {
    btnBatchDubbing.addEventListener("click", () => {
      triggerDubbingBatch(Array.from(state.selectedHistoryKeys), "both");
    });
  }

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

      let modeBadge = `<span class="status-tag" style="background:#3b0764;color:#c084fc;border:1px solid #7e22ce;">🎬 Cả hai</span>`;
      if (t.dub_mode === "vietsub_only") {
        modeBadge = `<span class="status-tag" style="background:#064e3b;color:#34d399;border:1px solid #059669;">📝 Chỉ Vietsub</span>`;
      } else if (t.dub_mode === "dub_only") {
        modeBadge = `<span class="status-tag" style="background:#1e1b4b;color:#818cf8;border:1px solid #4338ca;">🎙️ Thuyết minh</span>`;
      }

      const voiceDisplay = t.dub_mode === "vietsub_only"
        ? `<span class="status-tag" style="background:#1e293b;color:#94a3b8;border:1px solid #475569;">Gốc (100%)</span>`
        : `<span class="status-tag" style="background:#1e1b4b;color:#c084fc;border:1px solid #4338ca;">${voiceLabel}</span>`;

      const engineBadge = (t.translation_engine === "gemini")
        ? `<span class="status-tag" style="background:#172554;color:#60a5fa;border:1px solid #2563eb;">✨ Gemini AI</span>`
        : (t.translation_engine === "pyvideotrans")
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
        const displayTitle = t.translated_title || t.title;
        resultCol = `
          <button class="btn-sm btn-purple btn-preview" data-title="${encodeURIComponent(displayTitle)}" data-video="${videoBasename}" data-srt="${srtBasename || ''}">🎬 Xem video</button>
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
        <td>${modeBadge}</td>
        <td>${voiceDisplay}</td>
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
          const mode = t.dub_mode || "both";
          try {
            const resp = await fetch(`/api/dubbing/retry/${encodeURIComponent(key)}?translation_engine=${encodeURIComponent(engine)}&dub_mode=${mode}&sub_bg_box=${subBgBox}`, { method: "POST" });
            if (resp.ok) {
              showNotice("🔄 Đang thử lại tiến trình...", "info");
              fetchDubbingQueue();
            } else {
              const err = await resp.json();
              showNotice(`Lỗi: ${err.detail || 'Không thể thử lại'}`, "error");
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
    playerVideo.removeAttribute("src");
    playerVideo.load();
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
  // MODAL CONFIRM DELETE VIDEO & HISTORY
  // =========================================================
  let currentDeleteConfig = null;

  function openDeleteModal(config) {
    currentDeleteConfig = config;
    if (cbDeleteDiskFiles) cbDeleteDiskFiles.checked = true;

    if (config.type === "single") {
      deleteModalTitle.textContent = "🗑️ Xoá video";
      deleteModalMessage.innerHTML = `Bạn có chắc chắn muốn xoá video <strong>"${config.title}"</strong>?`;
    } else if (config.type === "batch") {
      deleteModalTitle.textContent = "🗑️ Xoá các video đã chọn";
      deleteModalMessage.innerHTML = `Bạn có chắc chắn muốn xoá <strong>${config.count} video</strong> đã được chọn?`;
    } else if (config.type === "all") {
      deleteModalTitle.textContent = "⚠️ CẢNH BÁO: Xoá toàn bộ lịch sử";
      deleteModalMessage.innerHTML = `Bạn có chắc chắn muốn <strong>xoá toàn bộ lịch sử video</strong> trong hệ thống?`;
    }

    if (deleteModal) deleteModal.style.display = "flex";
  }

  function closeDeleteModal() {
    if (deleteModal) deleteModal.style.display = "none";
    currentDeleteConfig = null;
  }

  if (btnCloseDeleteModal) btnCloseDeleteModal.addEventListener("click", closeDeleteModal);
  if (btnCancelDelete) btnCancelDelete.addEventListener("click", closeDeleteModal);
  if (deleteModal) {
    deleteModal.addEventListener("click", (e) => {
      if (e.target === deleteModal) closeDeleteModal();
    });
  }

  if (btnConfirmDelete) {
    btnConfirmDelete.addEventListener("click", async () => {
      if (!currentDeleteConfig) return;
      const deleteFiles = cbDeleteDiskFiles ? cbDeleteDiskFiles.checked : true;
      btnConfirmDelete.disabled = true;
      btnConfirmDelete.textContent = "Đang xoá...";

      try {
        if (currentDeleteConfig.type === "all") {
          const resp = await fetch("/api/catalog/clear-history", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ delete_files: deleteFiles }),
          });
          const res = await resp.json();
          if (resp.ok) {
            showNotice(`🗑️ Đã xoá toàn bộ ${res.cleared_count} video trong lịch sử! (Đã xoá ${res.files_deleted ? res.files_deleted.length : 0} tệp đĩa)`, "success", 4000);
            state.selectedHistoryKeys.clear();
            closeDeleteModal();
            fetchHistory();
            fetchDubbingQueue();
          } else {
            showNotice(`Lỗi xoá lịch sử: ${res.detail}`, "error");
          }
        } else {
          const keys = currentDeleteConfig.keys;
          const resp = await fetch("/api/catalog/delete", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ dedup_keys: keys, delete_files: deleteFiles }),
          });
          const res = await resp.json();
          if (resp.ok) {
            showNotice(`🗑️ Đã xoá ${res.deleted_count} video! (Đã xoá ${res.files_deleted ? res.files_deleted.length : 0} tệp đĩa)`, "success", 4000);
            keys.forEach((k) => state.selectedHistoryKeys.delete(k));
            closeDeleteModal();
            fetchHistory();
            fetchDubbingQueue();
          } else {
            showNotice(`Lỗi xoá video: ${res.detail}`, "error");
          }
        }
      } catch (e) {
        showNotice(`Lỗi mạng khi xoá: ${e.message}`, "error");
      } finally {
        btnConfirmDelete.disabled = false;
        btnConfirmDelete.textContent = "Xác nhận Xoá";
      }
    });
  }

  // =========================================================
  // GEMINI AI SETTINGS MODAL
  // =========================================================
  const btnGeminiSettings = document.getElementById("btn-gemini-settings");
  const geminiModal = document.getElementById("gemini-modal");
  const btnCloseGeminiModal = document.getElementById("btn-close-gemini-modal");
  const btnCancelGemini = document.getElementById("btn-cancel-gemini");
  const btnTestGemini = document.getElementById("btn-test-gemini");
  const btnSaveGemini = document.getElementById("btn-save-gemini");
  const inputGeminiKey = document.getElementById("input-gemini-key");
  const selectGeminiModel = document.getElementById("select-gemini-model");
  const cbGeminiTtsStyle = document.getElementById("cb-gemini-tts-style");
  const geminiKeyStatus = document.getElementById("gemini-key-status");
  const geminiTestResult = document.getElementById("gemini-test-result");

  function updateGeminiButtonBadge(hasKey) {
    if (!btnGeminiSettings) return;
    if (hasKey) {
      btnGeminiSettings.innerHTML = `<span>✨</span> Gemini AI (Đã bật)`;
      btnGeminiSettings.style.borderColor = "#10b981";
      btnGeminiSettings.style.color = "#34d399";
    } else {
      btnGeminiSettings.innerHTML = `<span>🔑</span> Gemini AI`;
      btnGeminiSettings.style.borderColor = "";
      btnGeminiSettings.style.color = "";
    }
  }

  async function loadGeminiSettingsUI() {
    try {
      const resp = await fetch("/api/settings/gemini");
      if (!resp.ok) return;
      const data = await resp.json();
      updateGeminiButtonBadge(data.has_api_key);
      if (geminiKeyStatus) {
        geminiKeyStatus.textContent = data.has_api_key
          ? `(Đã lưu: ${data.masked_key})`
          : "(Chưa có API Key)";
        geminiKeyStatus.style.color = data.has_api_key ? "#34d399" : "#fbbf24";
      }
      if (inputGeminiKey) {
        inputGeminiKey.value = data.has_api_key ? data.masked_key : "";
      }
      if (selectGeminiModel && data.gemini_model) {
        selectGeminiModel.value = data.gemini_model;
      }
      if (cbGeminiTtsStyle) {
        cbGeminiTtsStyle.checked = data.gemini_optimize_for_tts !== false;
      }
      // If Gemini key is configured, default dropdowns to Gemini AI
      if (data.has_api_key) {
        const s1 = document.getElementById("select-search-engine");
        const s2 = document.getElementById("select-engine");
        if (s1 && s1.querySelector('option[value="gemini"]')) s1.value = "gemini";
        if (s2 && s2.querySelector('option[value="gemini"]')) s2.value = "gemini";
      }
    } catch (e) {
      console.warn("Could not load Gemini settings:", e);
    }
  }

  function closeGeminiModal() {
    if (geminiModal) geminiModal.style.display = "none";
  }

  if (btnGeminiSettings) {
    btnGeminiSettings.addEventListener("click", async () => {
      if (geminiTestResult) geminiTestResult.style.display = "none";
      await loadGeminiSettingsUI();
      if (geminiModal) geminiModal.style.display = "flex";
    });
  }
  if (btnCloseGeminiModal) btnCloseGeminiModal.addEventListener("click", closeGeminiModal);
  if (btnCancelGemini) btnCancelGemini.addEventListener("click", closeGeminiModal);

  if (btnTestGemini) {
    btnTestGemini.addEventListener("click", async () => {
      btnTestGemini.disabled = true;
      btnTestGemini.textContent = "Đang kiểm tra...";
      if (geminiTestResult) {
        geminiTestResult.style.display = "block";
        geminiTestResult.style.background = "rgba(59,130,246,0.12)";
        geminiTestResult.style.color = "#93c5fd";
        geminiTestResult.textContent = "Đang gửi thử câu mẫu tới Google Gemini...";
      }
      try {
        const resp = await fetch("/api/settings/gemini/test", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            api_key: inputGeminiKey ? inputGeminiKey.value.trim() : "",
            model: selectGeminiModel ? selectGeminiModel.value : "gemini-flash-latest",
            optimize_for_tts: cbGeminiTtsStyle ? cbGeminiTtsStyle.checked : true,
          }),
        });
        const res = await resp.json();
        if (resp.ok) {
          if (geminiTestResult) {
            geminiTestResult.style.background = "rgba(16,185,129,0.15)";
            geminiTestResult.style.color = "#6ee7b7";
            geminiTestResult.textContent = `✅ Kết nối thành công (${res.model})! Dịch thử: "${res.sample || 'OK'}"`;
          }
        } else {
          if (geminiTestResult) {
            geminiTestResult.style.background = "rgba(225,29,72,0.15)";
            geminiTestResult.style.color = "#fda4af";
            geminiTestResult.textContent = `❌ ${res.detail || "Không thể kết nối"}`;
          }
        }
      } catch (e) {
        if (geminiTestResult) {
          geminiTestResult.style.background = "rgba(225,29,72,0.15)";
          geminiTestResult.style.color = "#fda4af";
          geminiTestResult.textContent = `❌ Lỗi mạng: ${e.message}`;
        }
      } finally {
        btnTestGemini.disabled = false;
        btnTestGemini.textContent = "⚡ Kiểm tra Key";
      }
    });
  }

  if (btnSaveGemini) {
    btnSaveGemini.addEventListener("click", async () => {
      btnSaveGemini.disabled = true;
      btnSaveGemini.textContent = "Đang lưu...";
      try {
        const rawKey = inputGeminiKey ? inputGeminiKey.value.trim() : "";
        const resp = await fetch("/api/settings/gemini", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            api_key: rawKey,
            clear_key: rawKey === "",
            model: selectGeminiModel ? selectGeminiModel.value : "gemini-flash-latest",
            optimize_for_tts: cbGeminiTtsStyle ? cbGeminiTtsStyle.checked : true,
          }),
        });
        const res = await resp.json();
        if (resp.ok) {
          updateGeminiButtonBadge(res.has_api_key);
          showNotice(
            res.has_api_key
              ? `✨ Đã lưu cấu hình Gemini AI (${res.gemini_model})! Bộ dịch đã sẵn sàng.`
              : "🔑 Đã xoá Gemini API Key (hệ thống sẽ dùng AI Phim Kịch Tính mặc định).",
            "success",
            4500
          );
          closeGeminiModal();
          loadGeminiSettingsUI();
        } else {
          showNotice(`Lỗi lưu cấu hình: ${res.detail}`, "error");
        }
      } catch (e) {
        showNotice(`Lỗi mạng: ${e.message}`, "error");
      } finally {
        btnSaveGemini.disabled = false;
        btnSaveGemini.textContent = "💾 Lưu cấu hình";
      }
    });
  }

  // =========================================================
  // INITIAL LOADS
  // =========================================================
  loadGeminiSettingsUI();
  fetchQueue();
  fetchHistory();
  fetchDubbingQueue();
  runSearch();
  startDubbingPolling();
});
