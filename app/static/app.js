(function () {
  const STORAGE_LANG = "sheetsnap_lang";
  const STORAGE_KEY = "sheetsnap_license_key";

  const state = {
    lang: localStorage.getItem(STORAGE_LANG) || ((navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en"),
    licenseKey: localStorage.getItem(STORAGE_KEY) || "",
    tier: "free",
    rows: [],
  };

  const el = {
    langToggleBtn: document.getElementById("langToggleBtn"),
    openLicenseBtn: document.getElementById("openLicenseBtn"),
    openLicenseFromCardBtn: document.getElementById("openLicenseFromCardBtn"),
    closeLicenseBtn: document.getElementById("closeLicenseBtn"),
    modalBackdrop: document.getElementById("modalBackdrop"),
    licenseModal: document.getElementById("licenseModal"),
    licenseInput: document.getElementById("licenseInput"),
    licenseStatusMsg: document.getElementById("licenseStatusMsg"),
    verifyLicenseBtn: document.getElementById("verifyLicenseBtn"),
    clearLicenseBtn: document.getElementById("clearLicenseBtn"),
    tierBadge: document.getElementById("tierBadge"),
    quotaText: document.getElementById("quotaText"),
    dropZone: document.getElementById("dropZone"),
    fileInput: document.getElementById("fileInput"),
    browseBtn: document.getElementById("browseBtn"),
    sampleBtn: document.getElementById("sampleBtn"),
    feedbackBanner: document.getElementById("feedbackBanner"),
    resultsSection: document.getElementById("resultsSection"),
    rowCountBadge: document.getElementById("rowCountBadge"),
    summaryGrid: document.getElementById("summaryGrid"),
    ledgerBody: document.getElementById("ledgerBody"),
    copySheetsBtn: document.getElementById("copySheetsBtn"),
    downloadCsvBtn: document.getElementById("downloadCsvBtn"),
    downloadXlsxBtn: document.getElementById("downloadXlsxBtn"),
    clearRowsBtn: document.getElementById("clearRowsBtn"),
  };

  function t(en, zh) {
    return state.lang === "zh" ? zh : en;
  }

  function applyLanguage() {
    document.documentElement.lang = state.lang === "zh" ? "zh-CN" : "en";
    document.querySelectorAll("[data-en]").forEach(function (node) {
      node.textContent = state.lang === "zh" ? node.getAttribute("data-zh") : node.getAttribute("data-en");
    });
    updateTierUI();
  }

  function updateTierUI(quota) {
    if (state.tier === "pro") {
      el.tierBadge.textContent = t("PRO TIER · 500/month · 5 files/batch", "PRO 专业版 · 每月 500 次 · 5 份批量");
      el.tierBadge.className = "pill pill-pro";
    } else {
      el.tierBadge.textContent = t("FREE TIER · 5/day · 1 file/batch", "免费版 · 每日 5 次 · 单次 1 份");
      el.tierBadge.className = "pill pill-free";
    }
    if (quota) {
      el.quotaText.textContent = t(
        `Quota used: ${quota.used}/${quota.limit} (${quota.remaining} remaining)`,
        `已用额度：${quota.used}/${quota.limit}（剩余 ${quota.remaining} 次）`
      );
    }
  }

  function showBanner(type, message) {
    el.feedbackBanner.className = "banner " + type;
    el.feedbackBanner.textContent = message;
    el.feedbackBanner.classList.remove("hidden");
  }

  function renderResults() {
    if (!state.rows.length) {
      el.resultsSection.classList.add("hidden");
      return;
    }
    el.resultsSection.classList.remove("hidden");
    el.rowCountBadge.textContent = state.rows.length + (state.lang === "zh" ? " 条记录" : " rows");

    const totalsByCurrency = {};
    state.rows.forEach(function (r) {
      const c = (r.currency || "USD").toUpperCase();
      totalsByCurrency[c] = (totalsByCurrency[c] || 0) + Number(r.total || 0);
    });

    el.summaryGrid.innerHTML = "";
    Object.keys(totalsByCurrency).forEach(function (cur) {
      const tile = document.createElement("div");
      tile.className = "summary-tile";
      tile.innerHTML =
        `<div class="label">${t("Total", "汇总")} (${cur})</div>` +
        `<div class="val">${cur} ${totalsByCurrency[cur].toFixed(2)}</div>`;
      el.summaryGrid.appendChild(tile);
    });

    const cols = ["date", "vendor", "currency", "subtotal", "tax", "total", "category", "invoice_number", "summary", "source_file"];
    const numericCols = new Set(["subtotal", "tax", "total"]);

    el.ledgerBody.innerHTML = "";
    state.rows.forEach(function (row, idx) {
      const tr = document.createElement("tr");
      cols.forEach(function (col) {
        const td = document.createElement("td");
        td.textContent = row[col] !== undefined && row[col] !== null ? String(row[col]) : "";
        if (col !== "source_file") {
          td.contentEditable = "true";
          td.addEventListener("blur", function () {
            const raw = td.textContent.trim();
            if (numericCols.has(col)) {
              const num = parseFloat(raw);
              state.rows[idx][col] = Number.isFinite(num) ? Math.round(num * 100) / 100 : 0;
            } else {
              state.rows[idx][col] = raw;
            }
            renderSummaryOnly();
          });
        }
        tr.appendChild(td);
      });
      el.ledgerBody.appendChild(tr);
    });
  }

  function renderSummaryOnly() {
    const totalsByCurrency = {};
    state.rows.forEach(function (r) {
      const c = (r.currency || "USD").toUpperCase();
      totalsByCurrency[c] = (totalsByCurrency[c] || 0) + Number(r.total || 0);
    });
    el.summaryGrid.innerHTML = "";
    Object.keys(totalsByCurrency).forEach(function (cur) {
      const tile = document.createElement("div");
      tile.className = "summary-tile";
      tile.innerHTML =
        `<div class="label">${t("Total", "汇总")} (${cur})</div>` +
        `<div class="val">${cur} ${totalsByCurrency[cur].toFixed(2)}</div>`;
      el.summaryGrid.appendChild(tile);
    });
  }

  async function extractFiles(fileList) {
    if (!fileList || !fileList.length) return;
    const formData = new FormData();
    for (let i = 0; i < fileList.length; i++) {
      formData.append("files", fileList[i]);
    }

    const headers = {};
    if (state.licenseKey) {
      headers["X-License-Key"] = state.licenseKey;
    }

    showBanner("info", t("Extracting with Gemini AI...", "正在调用 Gemini AI 智能识别..."));
    el.browseBtn.disabled = true;
    el.sampleBtn.disabled = true;

    try {
      const resp = await fetch("/api/extract", { method: "POST", headers, body: formData });
      const data = await resp.json();
      if (!resp.ok) {
        showBanner("error", data.detail || "Extraction failed.");
        return;
      }
      state.tier = data.tier || "free";
      updateTierUI(data.quota);
      if (Array.isArray(data.items) && data.items.length) {
        state.rows = state.rows.concat(data.items);
        renderResults();
        showBanner("success", t(`Extracted ${data.items.length} file(s) successfully.`, `成功识别 ${data.items.length} 份票据！`));
      }
      if (Array.isArray(data.errors) && data.errors.length) {
        showBanner("error", data.errors.map(function (e) { return e.file + ": " + e.error; }).join("; "));
      }
    } catch (err) {
      showBanner("error", t("Network error during extraction.", "请求失败，请检查网络后重试。"));
    } finally {
      el.browseBtn.disabled = false;
      el.sampleBtn.disabled = false;
      el.fileInput.value = "";
    }
  }

  async function downloadFile(endpoint, filename) {
    if (!state.rows.length) return;
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rows: state.rows }),
    });
    if (!resp.ok) {
      showBanner("error", t("Export failed.", "导出失败。"));
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  async function copyTsv() {
    if (!state.rows.length) return;
    const headers = ["Date", "Vendor", "Currency", "Subtotal", "Tax", "Total", "Category", "Invoice Number", "Summary", "Source File"];
    const keys = ["date", "vendor", "currency", "subtotal", "tax", "total", "category", "invoice_number", "summary", "source_file"];
    const lines = [headers.join("\t")].concat(
      state.rows.map(function (r) {
        return keys.map(function (k) { return String(r[k] ?? "").replace(/[\t\r\n]+/g, " "); }).join("\t");
      })
    );
    await navigator.clipboard.writeText(lines.join("\n"));
    showBanner("success", t("Copied! Open Google Sheets and press Ctrl/Cmd+V.", "已复制 TSV！打开 Google Sheets 按 Ctrl/Cmd+V 即可直接分列粘贴。"));
  }

  async function verifyStoredOrInputKey(keyToCheck, silent) {
    if (!keyToCheck) {
      state.tier = "free";
      updateTierUI();
      return;
    }
    try {
      const resp = await fetch("/api/license/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ license_key: keyToCheck }),
      });
      const data = await resp.json();
      if (data.valid) {
        state.licenseKey = keyToCheck;
        state.tier = "pro";
        localStorage.setItem(STORAGE_KEY, keyToCheck);
        updateTierUI({ used: data.quota.used, limit: data.quota.limit, remaining: Math.max(0, data.quota.limit - data.quota.used) });
        if (!silent) {
          el.licenseStatusMsg.textContent = t("Pro activated! Closing...", "Pro 已激活！");
          setTimeout(closeModal, 700);
        }
      } else {
        state.tier = "free";
        if (!silent) {
          el.licenseStatusMsg.textContent = data.reason || t("Invalid license key.", "激活码无效或已过期。");
        }
      }
    } catch (_) {
      if (!silent) el.licenseStatusMsg.textContent = t("Verification error.", "验证服务暂不可用。");
    }
  }

  function openModal() {
    el.licenseInput.value = state.licenseKey;
    el.licenseStatusMsg.textContent = "";
    el.licenseModal.classList.remove("hidden");
  }

  function closeModal() {
    el.licenseModal.classList.add("hidden");
  }

  el.langToggleBtn.addEventListener("click", function () {
    state.lang = state.lang === "en" ? "zh" : "en";
    localStorage.setItem(STORAGE_LANG, state.lang);
    applyLanguage();
    if (state.rows.length) renderResults();
  });

  el.browseBtn.addEventListener("click", function (e) {
    e.stopPropagation();
    el.fileInput.click();
  });

  el.dropZone.addEventListener("click", function () {
    el.fileInput.click();
  });

  el.fileInput.addEventListener("change", function () {
    extractFiles(el.fileInput.files);
  });

  el.dropZone.addEventListener("dragover", function (e) {
    e.preventDefault();
    el.dropZone.classList.add("dragover");
  });

  el.dropZone.addEventListener("dragleave", function () {
    el.dropZone.classList.remove("dragover");
  });

  el.dropZone.addEventListener("drop", function (e) {
    e.preventDefault();
    el.dropZone.classList.remove("dragover");
    extractFiles(e.dataTransfer.files);
  });

  el.sampleBtn.addEventListener("click", async function (e) {
    e.stopPropagation();
    const resp = await fetch("/static/sample-invoice.png");
    const blob = await resp.blob();
    const file = new File([blob], "sample-invoice.png", { type: "image/png" });
    extractFiles([file]);
  });

  el.copySheetsBtn.addEventListener("click", copyTsv);
  el.downloadCsvBtn.addEventListener("click", function () { downloadFile("/api/export/csv", "sheetsnap-ledger.csv"); });
  el.downloadXlsxBtn.addEventListener("click", function () { downloadFile("/api/export/xlsx", "sheetsnap-ledger.xlsx"); });
  el.clearRowsBtn.addEventListener("click", function () {
    state.rows = [];
    renderResults();
  });

  el.openLicenseBtn.addEventListener("click", openModal);
  if (el.openLicenseFromCardBtn) el.openLicenseFromCardBtn.addEventListener("click", openModal);
  el.closeLicenseBtn.addEventListener("click", closeModal);
  el.modalBackdrop.addEventListener("click", closeModal);

  el.verifyLicenseBtn.addEventListener("click", function () {
    verifyStoredOrInputKey(el.licenseInput.value.trim(), false);
  });

  el.clearLicenseBtn.addEventListener("click", function () {
    state.licenseKey = "";
    state.tier = "free";
    localStorage.removeItem(STORAGE_KEY);
    el.licenseInput.value = "";
    el.licenseStatusMsg.textContent = t("License cleared.", "已清除激活码。");
    updateTierUI();
  });

  applyLanguage();
  if (state.licenseKey) {
    verifyStoredOrInputKey(state.licenseKey, true);
  }
})();
