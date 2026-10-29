/**
 * Chinese Viral Video Factory (CVVF) — Frontend Application
 * MVP v1.0: Video Discovery, Selection, Download Queue & History
 */

document.addEventListener("DOMContentLoaded", () => {
  // Global State
  const state = {
    activeTab: "tab-search",
    searchResults: [],
    selectedKeys: new Set(),
    queueItems: [],
    historyItems: [],
    queuePollInterval: null,
  };

  // DOM Elements
  const tabs = document.querySelectorAll(".nav-tab");
  const tabContents = document.querySelectorAll(".tab-content");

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

  const searchLoading = document.getElementById("search-loading");
  const searchEmpty = document.getElementById("search-empty");
  const videoResultsGrid = document.getElementById("video-results-grid");

  const queueTableBody = document.getElementById("queue-table-body");
  const queueEmpty = document.getElementById("queue-empty");
  const btnRefreshQueue = document.getElementById("btn-refresh-queue");
  const badgeQueueCount = document.getElementById("badge-queue-count");

  const historyTableBody = document.getElementById("history-table-body");
  const historyEmpty = document.getElementById("history-empty");
  const btnRefreshHistory = document.getElementById("btn-refresh-history");
  const btnOpenFolder = document.getElementById("btn-open-folder");
  const btnOpenFolderHistory = document.getElementById("btn-open-folder-history");
  const badgeHistoryCount = document.getElementById("badge-history-count");
  const historySummaryStats = document.getElementById("history-summary-stats");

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

  // Format numbers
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
      }
    });
  });

  // Open Downloads Folder
  async function openDownloadsFolder() {
    try {
      const resp = await fetch("/api/open-downloads", { method: "POST" });
      const data = await resp.json();
      if (resp.ok) {
        showNotice(`📂 Đã mở thư mục: ${data.folder}`, "success", 4000);
      } else {
        showNotice(`Không thể mở thư mục: ${data.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi kết nối máy chủ: ${e.message}`, "error");
    }
  }

  btnOpenFolder.addEventListener("click", openDownloadsFolder);
  if (btnOpenFolderHistory) {
    btnOpenFolderHistory.addEventListener("click", openDownloadsFolder);
  }

  // =========================================================
  // SEARCH EXECUTION & RENDERING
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

      // Scored viral explanation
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
          <div class="card-title" title="${v.title}">${v.title}</div>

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
            <a href="${v.canonical_url}" target="_blank" rel="noopener" class="link-original">Xem video gốc ↗</a>
          </div>
        </div>
      `;

      // Checkbox listener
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

      videoResultsGrid.appendChild(card);
    });
  }

  // =========================================================
  // MULTI-SELECT HANDLERS
  // =========================================================
  function updateSelectionSummary() {
    const totalSelectable = state.searchResults.filter(
      (v) => v.download_status !== "DOWNLOADED"
    ).length;
    const selectedCount = state.selectedKeys.size;

    selectionStatusText.textContent = `Đã chọn: ${selectedCount} video | Sẵn sàng tải: ${totalSelectable} video`;
    btnDownloadCount.textContent = selectedCount;
    btnDownloadSelected.disabled = selectedCount === 0;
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

  // =========================================================
  // DOWNLOAD ENQUEUE & EXECUTION
  // =========================================================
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

        // Switch to Queue tab
        document.querySelector('.nav-tab[data-tab="tab-queue"]').click();
        startQueuePolling();
      } else {
        showNotice(`Lỗi đưa vào hàng đợi: ${res.detail}`, "error");
      }
    } catch (e) {
      showNotice(`Lỗi mạng khi tải: ${e.message}`, "error");
    } finally {
      btnDownloadSelected.disabled = false;
      btnDownloadSelected.innerHTML = `<span>⬇️</span> TẢI VIDEO ĐÃ CHỌN (<span id="btn-download-count">${state.selectedKeys.size}</span>)`;
    }
  });

  // =========================================================
  // QUEUE MONITORING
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
          <div style="font-weight:600;color:#fff;">${t.title}</div>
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
  // DOWNLOAD HISTORY & DISK SYNC
  // =========================================================
  async function fetchHistory() {
    try {
      const resp = await fetch("/api/download/history");
      const data = await resp.json();
      state.historyItems = data.history || [];
      renderHistoryTable(state.historyItems);
      badgeHistoryCount.textContent = data.stats?.downloaded || 0;
      historySummaryStats.textContent = `Đã tải: ${data.stats?.downloaded || 0} video | Thất bại: ${data.stats?.failed || 0} | File bị mất: ${data.stats?.file_missing || 0}`;
    } catch (e) {
      console.error("History fetch error:", e);
    }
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
      const timeStr = item.download_completed_time
        ? new Date(item.download_completed_time).toLocaleString("vi-VN")
        : "--";

      const diskStatus = item.file_exists_on_disk
        ? `<span class="status-tag downloaded">🟢 File tồn tại</span>`
        : `<span class="status-tag failed">🔴 File bị mất/đã xóa</span>`;

      row.innerHTML = `
        <td><img src="${thumbUrl}" class="table-thumb" loading="lazy" onerror="this.src='https://images.unsplash.com/photo-1536240478700-b869070f9279?w=200'"></td>
        <td>
          <div style="font-weight:600;color:#fff;">${item.original_title}</div>
          <div style="font-size:11px;color:var(--text-dim);font-family:var(--font-mono);">${item.downloaded_file_path || "Chưa có đường dẫn"}</div>
        </td>
        <td style="font-family:var(--font-mono);font-size:12px;">${durationStr || "--"}</td>
        <td style="font-family:var(--font-mono);font-size:12px;color:#38bdf8;">${sizeStr}</td>
        <td style="font-size:12px;color:var(--text-muted);">${timeStr}</td>
        <td>${diskStatus}</td>
        <td>
          <a href="${item.canonical_url}" target="_blank" rel="noopener" class="btn-sm btn-outline" style="text-decoration:none;">Xem gốc ↗</a>
        </td>
      `;

      historyTableBody.appendChild(row);
    });
  }

  btnRefreshHistory.addEventListener("click", fetchHistory);

  // Initial loads
  fetchQueue();
  fetchHistory();
  // Auto-run initial search so user sees live trending short dramas right away!
  runSearch();
});
