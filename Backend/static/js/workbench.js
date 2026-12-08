(function () {
  const form = document.getElementById("wi-rec-authoring-form");
  if (!form) return;

  const searchUrl = form.dataset.searchUrl;
  const analyzeUrlTpl = form.dataset.analyzeUrlTpl;

  const categorySelect = document.getElementById("id_category");
  const exchangeSelect = document.getElementById("id_exchange");
  const hiddenUnderlying = document.getElementById("id_underlying_symbol");

  const validityGroup = document.getElementById("wi-validity-group");
  const validitySelect = document.getElementById("id_validity");
  const expiryGroup = document.getElementById("wi-expiry-group");
  const expiryInput = document.getElementById("id_expiry_date");
  const strategyTypeGroup = document.getElementById("wi-strategy-type-group");
  const strategyTypeSelect = document.getElementById("id_strategy_type");
  const equityDirectionGroup = document.getElementById("wi-equity-direction-group");
  const equityDirectionSelect = document.getElementById("id_equity_direction");

  const quoteCompanyEl = document.getElementById("wi-quote-company");
  const quotePriceEl = document.getElementById("wi-quote-price");
  const quoteMetaEl = document.getElementById("wi-quote-meta");

  const strategyQtySummaryEl = document.getElementById("wi-strategy-qty-summary");
  const strategyTotalValueEl = document.getElementById("wi-strategy-total-value");

  const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const CATEGORY_ALLOWED_TYPES = {
    EQUITY: ["EQ"],
    FUTURES: ["FUT"],
    OPTIONS: ["CE", "PE"],
    INDEX: ["INDEX"],
  };
  const CATEGORY_PLACEHOLDERS = {
    EQUITY: "Search company name or stock symbol (e.g. Reliance, TCS)...",
    FUTURES: "Search futures contract by symbol or name...",
    OPTIONS: "Search options contract (CE/PE, strike, symbol)...",
    INDEX: "Search index instrument...",
  };

  let currentPrice = null;
  const instrumentCache = new Map();

  // Hydrate initial instrument metadata from server JSON
  const metaScript = document.getElementById("wi-leg-instrument-meta");
  if (metaScript && metaScript.textContent) {
    try {
      const parsed = JSON.parse(metaScript.textContent);
      Object.keys(parsed).forEach(function (k) {
        instrumentCache.set(String(k), parsed[k]);
      });
    } catch (e) {}
  }

  function formatINR(val) {
    if (val === null || val === undefined || isNaN(val)) return "—";
    return "₹" + Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function formatISOToDDMMMYYYY(dateStr) {
    if (!dateStr) return "";
    if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
      const parts = dateStr.split("-");
      const year = parts[0];
      const monthIdx = parseInt(parts[1], 10) - 1;
      const day = parts[2];
      if (monthIdx >= 0 && monthIdx < 12) {
        return `${day}-${MONTHS_SHORT[monthIdx]}-${year}`;
      }
    }
    return dateStr;
  }

  function getSelectedExchangeCode() {
    if (!exchangeSelect) return "";
    const opt = exchangeSelect.selectedOptions && exchangeSelect.selectedOptions[0];
    return opt && opt.value ? opt.text.trim().toUpperCase() : "";
  }

  function getSelectedCategory() {
    return categorySelect ? (categorySelect.value || "").toUpperCase() : "";
  }

  function formatInstrumentInputLabel(inst, cat) {
    if (!inst) return "";
    const category = cat || getSelectedCategory();
    if (category === "EQUITY" || inst.instrument_type === "EQ") {
      const comp = inst.company_name || inst.underlying_symbol || inst.trading_symbol;
      return comp === inst.trading_symbol ? comp : `${comp} (${inst.trading_symbol})`;
    }
    if (category === "OPTIONS" || inst.instrument_type === "CE" || inst.instrument_type === "PE") {
      const parts = [inst.trading_symbol];
      if (inst.option_type) parts.push(inst.option_type);
      if (inst.strike_price) parts.push("Strike " + Number(inst.strike_price));
      if (inst.expiry_date) parts.push("Exp " + formatISOToDDMMMYYYY(inst.expiry_date));
      return parts.join(" • ");
    }
    const parts = [inst.trading_symbol];
    if (inst.expiry_date) parts.push("Exp " + formatISOToDDMMMYYYY(inst.expiry_date));
    return parts.join(" • ");
  }

  function formatInstrumentMetaLine(inst, cat) {
    if (!inst) return "";
    const category = cat || getSelectedCategory();
    const lotText = inst.lot_size ? "Lot Size: " + inst.lot_size : "Lot Size: Missing";
    const unitText = inst.quantity_unit ? "Unit: " + inst.quantity_unit : "Unit: Missing";
    if (category === "EQUITY" || inst.instrument_type === "EQ") {
      return `${inst.exchange_code || "NSE"} • ${inst.trading_symbol} • ${lotText} • ${unitText}`;
    }
    if (category === "FUTURES" || inst.instrument_type === "FUT") {
      const parts = [`${inst.exchange_code || "NSE"} Futures`];
      if (inst.expiry_date) parts.push("Exp " + formatISOToDDMMMYYYY(inst.expiry_date));
      parts.push(lotText, unitText);
      return parts.join(" • ");
    }
    if (category === "OPTIONS" || inst.instrument_type === "CE" || inst.instrument_type === "PE") {
      const parts = [`${inst.exchange_code || "NSE"} ${inst.option_type || inst.instrument_type}`];
      if (inst.strike_price) parts.push("Strike " + Number(inst.strike_price));
      if (inst.expiry_date) parts.push("Exp " + formatISOToDDMMMYYYY(inst.expiry_date));
      parts.push(lotText, unitText);
      return parts.join(" • ");
    }
    return `${inst.exchange_code || ""} • ${inst.trading_symbol} • ${lotText} • ${unitText}`;
  }

  function syncUnderlyingFromFirstLeg() {
    if (!hiddenUnderlying) return;
    const firstRow = Array.from(document.querySelectorAll("[data-leg-row]")).find(function (r) {
      return r.style.display !== "none";
    });
    const instSel = firstRow ? firstRow.querySelector('select[name$="-instrument"]') : null;
    if (instSel && instSel.value) {
      const inst = instrumentCache.get(String(instSel.value));
      if (inst) {
        hiddenUnderlying.value = (inst.underlying_symbol || inst.trading_symbol || "").toUpperCase();
      }
    }
  }

  function getLegInstrumentMeta(row) {
    const instSel = row.querySelector('select[name$="-instrument"]');
    if (!instSel || !instSel.value) {
      return { hasInstrument: false, valid: false, lotSize: null, quantityUnit: null, requiresWholeLots: false, inst: null };
    }
    const inst = instrumentCache.get(String(instSel.value)) || null;
    const parsedLot = inst && inst.lot_size !== null && inst.lot_size !== undefined ? parseInt(inst.lot_size, 10) : NaN;
    const lotSize = !isNaN(parsedLot) && parsedLot >= 1 ? parsedLot : null;
    const quantityUnit = inst && typeof inst.quantity_unit === "string" && inst.quantity_unit.trim() ? inst.quantity_unit.trim() : null;
    const requiresWholeLots = Boolean(
      inst && (inst.requires_whole_lots || ["FUT", "CE", "PE"].includes(inst.instrument_type))
    );
    return {
      hasInstrument: true,
      valid: lotSize !== null && quantityUnit !== null,
      lotSize: lotSize,
      quantityUnit: quantityUnit,
      requiresWholeLots: requiresWholeLots,
      inst: inst,
    };
  }

  function getLegQuantityMetrics(row) {
    const qtyInput = row.querySelector('input[name$="-recommended_quantity"]');
    const qtyTypeSel = row.querySelector('select[name$="-quantity_type"]');
    const rawQty = qtyInput ? parseInt(qtyInput.value || "0", 10) : 1;
    const qty = isNaN(rawQty) || rawQty < 0 ? 0 : rawQty;
    const qtyType = qtyTypeSel && qtyTypeSel.value === "UNITS" ? "UNITS" : "LOTS";
    const meta = getLegInstrumentMeta(row);

    if (!meta.valid) {
      return {
        qtyType,
        qty,
        hasInstrument: meta.hasInstrument,
        validMeta: false,
        lotSize: null,
        quantityUnit: meta.quantityUnit || "",
        requiresWholeLots: meta.requiresWholeLots,
        inst: meta.inst,
        lots: null,
        units: null,
        isWholeLotMultiple: false,
      };
    }

    if (qtyType === "LOTS") {
      return {
        qtyType,
        qty,
        hasInstrument: true,
        validMeta: true,
        lotSize: meta.lotSize,
        quantityUnit: meta.quantityUnit,
        requiresWholeLots: meta.requiresWholeLots,
        inst: meta.inst,
        lots: qty,
        units: qty * meta.lotSize,
        isWholeLotMultiple: true,
      };
    }
    const isWholeLotMultiple = qty % meta.lotSize === 0;
    return {
      qtyType,
      qty,
      hasInstrument: true,
      validMeta: true,
      lotSize: meta.lotSize,
      quantityUnit: meta.quantityUnit,
      requiresWholeLots: meta.requiresWholeLots,
      inst: meta.inst,
      lots: isWholeLotMultiple ? qty / meta.lotSize : null,
      units: qty,
      isWholeLotMultiple: isWholeLotMultiple,
    };
  }

  function updateLegConversionDisplay(row) {
    if (!row) return;
    const m = getLegQuantityMetrics(row);
    if (m.validMeta) {
      row.dataset.lotSize = String(m.lotSize);
      row.dataset.qtyUnit = m.quantityUnit;
    } else {
      delete row.dataset.lotSize;
      delete row.dataset.qtyUnit;
    }
    if (!row.dataset.currentQtyType) {
      row.dataset.currentQtyType = m.qtyType;
    }

    const convEl = row.querySelector("[data-qty-conversion]");
    if (convEl) {
      convEl.style.color = "";
      if (!m.hasInstrument) {
        convEl.textContent = "Select an instrument to calculate lot/unit conversion.";
      } else if (!m.validMeta) {
        convEl.style.color = "#f59e0b";
        convEl.textContent = "Missing lot size or quantity unit metadata for selected instrument.";
      } else if (m.qtyType === "LOTS") {
        convEl.textContent =
          "Lot Size: " + m.lotSize +
          " • " + m.lots + " lot" + (m.lots === 1 ? "" : "s") +
          " = " + m.units + " " + m.quantityUnit;
      } else if (m.isWholeLotMultiple) {
        convEl.textContent =
          "Lot Size: " + m.lotSize +
          " • " + m.units + " " + m.quantityUnit +
          " = " + m.lots + " lot" + (m.lots === 1 ? "" : "s");
      } else if (m.requiresWholeLots) {
        convEl.style.color = "#f59e0b";
        convEl.textContent =
          "Must be a multiple of lot size (" + m.lotSize + " " + m.quantityUnit + ") for " +
          (m.inst ? m.inst.trading_symbol : "this contract") + ".";
      } else {
        convEl.textContent =
          "Lot Size: " + m.lotSize + " • " + m.units + " " + m.quantityUnit;
      }
    }

    const summaryEl = row.querySelector("[data-leg-summary]");
    if (summaryEl) {
      const sideSel = row.querySelector('select[name$="-transaction_type"]');
      const prodSel = row.querySelector('select[name$="-product_type"]');
      const minInput = row.querySelector('input[name$="-entry_price_min"]');
      const maxInput = row.querySelector('input[name$="-entry_price_max"]');
      const targetInput = row.querySelector('input[name$="-target_price"]');
      const slInput = row.querySelector('input[name$="-stop_loss_price"]');
      const side = sideSel ? sideSel.value : "BUY";
      const prod = prodSel ? prodSel.value : "NRML";
      let qtyLabel = m.qty + " " + m.qtyType;
      if (m.validMeta) {
        qtyLabel = m.qtyType === "LOTS"
          ? m.qty + " LOTS (" + m.units + " " + m.quantityUnit + ")"
          : m.qty + " " + m.quantityUnit.toUpperCase() + (m.isWholeLotMultiple ? " (" + m.lots + " lots)" : "");
      }
      const parts = [side, prod, qtyLabel];
      const minV = minInput ? minInput.value : "";
      const maxV = maxInput ? maxInput.value : "";
      if (minV || maxV) {
        parts.push("Entry: " + (minV || "\u2014") + "\u2013" + (maxV || "\u2014"));
      }
      const tgtV = targetInput ? targetInput.value : "";
      const slV = slInput ? slInput.value : "";
      if (tgtV) parts.push("Target: " + tgtV + " pts");
      if (slV) parts.push("SL: " + slV + " pts");
      summaryEl.textContent = parts.join(" \u2022 ");
    }
  }

  function convertLegQuantityOnTypeChange(row) {
    if (!row) return;
    const qtyInput = row.querySelector('input[name$="-recommended_quantity"]');
    const qtyTypeSel = row.querySelector('select[name$="-quantity_type"]');
    if (!qtyInput || !qtyTypeSel) return;

    const prevType = row.dataset.currentQtyType || "LOTS";
    const nextType = qtyTypeSel.value === "UNITS" ? "UNITS" : "LOTS";
    if (prevType !== nextType) {
      const meta = getLegInstrumentMeta(row);
      const rawQty = parseInt(qtyInput.value || "0", 10);
      if (meta.valid && !isNaN(rawQty) && rawQty > 0) {
        if (prevType === "LOTS" && nextType === "UNITS") {
          qtyInput.value = String(Math.max(1, rawQty * meta.lotSize));
        } else if (prevType === "UNITS" && nextType === "LOTS") {
          qtyInput.value = String(Math.max(1, Math.round(rawQty / meta.lotSize)));
        }
      }
      row.dataset.currentQtyType = nextType;
    }
    updateLegConversionDisplay(row);
  }

  function updateEstimatedTotal() {
    const legRows = Array.from(document.querySelectorAll("[data-leg-row]")).filter(function (r) {
      return r.style.display !== "none";
    });

    let totalEstVal = 0;
    let hasPrice = false;
    let totalLots = 0;
    let totalUnits = 0;
    let lotsModeCount = 0;
    let unitsModeCount = 0;

    legRows.forEach(function (row) {
      updateLegConversionDisplay(row);
      const m = getLegQuantityMetrics(row);
      const minInput = row.querySelector('input[name$="-entry_price_min"]');
      const maxInput = row.querySelector('input[name$="-entry_price_max"]');

      const pMin = minInput && minInput.value ? parseFloat(minInput.value) : null;
      const pMax = maxInput && maxInput.value ? parseFloat(maxInput.value) : null;
      const legPrice = pMin !== null ? pMin : (pMax !== null ? pMax : currentPrice);

      if (m.validMeta) {
        if (m.qtyType === "LOTS") {
          lotsModeCount += 1;
          totalLots += m.lots;
        } else {
          unitsModeCount += 1;
        }
        totalUnits += m.units;

        if (legPrice !== null && !isNaN(legPrice) && m.units > 0) {
          totalEstVal += legPrice * m.units;
          hasPrice = true;
        }
      }
    });

    if (strategyQtySummaryEl) {
      const legCount = legRows.length;
      let summaryText = legCount + (legCount === 1 ? " leg configured" : " legs configured");
      if (lotsModeCount > 0 && unitsModeCount === 0) {
        summaryText += " \u2022 " + totalLots + " lot(s) (" + totalUnits + " units)";
      } else if (lotsModeCount === 0 && totalUnits > 0) {
        summaryText += " \u2022 " + totalUnits + " unit(s)";
      } else if (totalUnits > 0) {
        summaryText += " \u2022 " + totalLots + " lot(s) + units-mode (" + totalUnits + " total units)";
      }
      strategyQtySummaryEl.textContent = summaryText;
    }

    if (strategyTotalValueEl) {
      if (hasPrice && totalEstVal > 0) {
        strategyTotalValueEl.textContent = formatINR(totalEstVal);
        strategyTotalValueEl.dataset.rawTotal = totalEstVal.toFixed(2);
      } else {
        strategyTotalValueEl.textContent = "—";
        delete strategyTotalValueEl.dataset.rawTotal;
      }
    }
  }

  function syncLegCategoryUI(row) {
    const cat = getSelectedCategory();

    const qtyTypeGroup = row.querySelector("[data-qty-type-group]");
    const qtyTypeSel = row.querySelector('select[name$="-quantity_type"]');
    if (qtyTypeGroup) {
      qtyTypeGroup.style.display = "";
    }
    if (qtyTypeSel && !row.dataset.currentQtyType) {
      row.dataset.currentQtyType = qtyTypeSel.value === "UNITS" ? "UNITS" : "LOTS";
    }
    updateLegConversionDisplay(row);

    const searchInput = row.querySelector(".wi-inst-search");
    if (searchInput) {
      searchInput.placeholder = CATEGORY_PLACEHOLDERS[cat] || "Search company or contract...";
    }
  }

  function syncCategoryFields(selectedInstHasExpiry) {
    if (!categorySelect) return;
    const cat = getSelectedCategory();
    const isEquity = cat === "EQUITY";
    const isIndex = cat === "INDEX";
    const showExpiry = cat === "FUTURES" || cat === "OPTIONS" || (isIndex && Boolean(selectedInstHasExpiry));

    if (validityGroup && validitySelect) {
      validityGroup.style.display = isEquity ? "none" : "";
      validitySelect.disabled = isEquity;
      if (isEquity) validitySelect.removeAttribute("required");
    }

    if (expiryGroup && expiryInput) {
      expiryGroup.style.display = showExpiry ? "" : "none";
      expiryInput.disabled = !showExpiry;
      if (!showExpiry) {
        expiryInput.removeAttribute("required");
        expiryInput.value = "";
      }
    }

    if (strategyTypeGroup && strategyTypeSelect) {
      strategyTypeGroup.style.display = isEquity ? "none" : "";
      strategyTypeSelect.disabled = isEquity;
      if (isEquity) strategyTypeSelect.removeAttribute("required");
    }

    if (equityDirectionGroup && equityDirectionSelect) {
      equityDirectionGroup.style.display = isEquity ? "" : "none";
      equityDirectionSelect.disabled = !isEquity;
    }

    document.querySelectorAll("[data-leg-row]").forEach(syncLegCategoryUI);
  }

  function ensureLegOption(selectEl, inst) {
    if (!selectEl || !inst) return;
    let opt = Array.from(selectEl.options).find(function (o) {
      return String(o.value) === String(inst.id);
    });
    if (!opt) {
      opt = document.createElement("option");
      opt.value = String(inst.id);
      opt.textContent = inst.exchange_code + ":" + inst.trading_symbol;
      selectEl.appendChild(opt);
    }
    selectEl.value = String(inst.id);
    selectEl.dispatchEvent(new Event("change", { bubbles: true }));
  }

  async function fetchMarketQuote(instrumentId) {
    if (!instrumentId || !analyzeUrlTpl) return;
    if (quotePriceEl) quotePriceEl.textContent = "Loading...";
    if (quoteMetaEl) quoteMetaEl.textContent = "";

    try {
      const url = analyzeUrlTpl.replace("0", String(instrumentId));
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) throw new Error("Quote fetch failed");
      const data = await res.json();
      const inst = data.instrument || {};
      const md = data.market_data || {};

      if (inst.id) {
        const prev = instrumentCache.get(String(inst.id)) || {};
        instrumentCache.set(String(inst.id), Object.assign({}, prev, inst));
      }
      if (quoteCompanyEl) {
        quoteCompanyEl.textContent = (inst.company_name || inst.underlying_symbol) + " (" + inst.trading_symbol + ")";
      }

      if (md.available && md.last_price !== null && md.last_price !== undefined) {
        currentPrice = Number(md.last_price);
        if (quotePriceEl) quotePriceEl.textContent = formatINR(currentPrice);
        if (quoteMetaEl) {
          const ts = md.timestamp ? md.timestamp.slice(0, 19).replace("T", " ") : "";
          quoteMetaEl.textContent = (md.provider || "Market Feed") + (ts ? " • " + ts : "");
        }
      } else {
        currentPrice = null;
        if (quotePriceEl) quotePriceEl.textContent = "Unavailable";
        if (quoteMetaEl) quoteMetaEl.textContent = "Live market price unavailable";
      }
      updateEstimatedTotal();
    } catch (err) {
      currentPrice = null;
      if (quotePriceEl) quotePriceEl.textContent = "Unavailable";
      if (quoteMetaEl) quoteMetaEl.textContent = "Unable to reach market data provider";
      updateEstimatedTotal();
    }
  }

  function clearLegInstrument(row, warnMsg) {
    const instSel = row.querySelector('select[name$="-instrument"]');
    const searchInput = row.querySelector(".wi-inst-search");
    const clearBtn = row.querySelector(".wi-inst-clear");
    const metaEl = row.querySelector("[data-inst-meta]");
    const dropdown = row.querySelector(".wi-inst-dropdown");

    if (instSel) {
      instSel.value = "";
      instSel.dispatchEvent(new Event("change", { bubbles: true }));
    }
    if (searchInput) searchInput.value = "";
    if (clearBtn) clearBtn.style.display = "none";
    if (dropdown) dropdown.style.display = "none";
    if (metaEl) {
      metaEl.textContent = warnMsg || "";
      metaEl.classList.toggle("wi-inst-meta--warn", Boolean(warnMsg));
    }
    updateLegConversionDisplay(row);
  }

  function initLegInstrumentPicker(row) {
    if (!row || row.dataset.instPickerWired) return;
    row.dataset.instPickerWired = "1";

    const instSel = row.querySelector('select[name$="-instrument"]');
    const picker = row.querySelector("[data-inst-picker]");
    const searchInput = row.querySelector(".wi-inst-search");
    const clearBtn = row.querySelector(".wi-inst-clear");
    const dropdown = row.querySelector(".wi-inst-dropdown");
    const metaEl = row.querySelector("[data-inst-meta]");
    if (!instSel || !picker || !searchInput || !dropdown) return;

    let timer = null;
    let activeIdx = -1;
    let lastResults = [];

    // Hydrate initial selection (for edit mode or validation re-render)
    if (instSel.value) {
      const initialInst = instrumentCache.get(String(instSel.value));
      if (initialInst) {
        searchInput.value = formatInstrumentInputLabel(initialInst);
        if (clearBtn) clearBtn.style.display = "";
        if (metaEl) metaEl.textContent = formatInstrumentMetaLine(initialInst);
      } else {
        const opt = instSel.options[instSel.selectedIndex];
        if (opt && opt.value) searchInput.value = opt.text;
        if (clearBtn) clearBtn.style.display = "";
      }
    }

    function closeDropdown() {
      dropdown.style.display = "none";
      searchInput.setAttribute("aria-expanded", "false");
      activeIdx = -1;
    }

    function selectInstrument(inst) {
      instrumentCache.set(String(inst.id), inst);
      ensureLegOption(instSel, inst);
      searchInput.value = formatInstrumentInputLabel(inst);
      if (clearBtn) clearBtn.style.display = "";
      if (metaEl) {
        metaEl.textContent = formatInstrumentMetaLine(inst);
        metaEl.classList.remove("wi-inst-meta--warn");
      }
      if (expiryInput && inst.expiry_date && getSelectedCategory() !== "EQUITY") {
        expiryInput.value = formatISOToDDMMMYYYY(inst.expiry_date);
      }
      syncCategoryFields(Boolean(inst.expiry_date));
      syncUnderlyingFromFirstLeg();
      closeDropdown();

      const firstVisible = Array.from(document.querySelectorAll("[data-leg-row]")).find(function (r) {
        return r.style.display !== "none";
      });
      if (firstVisible === row) {
        fetchMarketQuote(inst.id);
      } else {
        updateEstimatedTotal();
      }
    }

    function highlightOption(idx) {
      const items = dropdown.querySelectorAll(".wi-inst-option");
      items.forEach(function (el, i) {
        el.classList.toggle("is-active", i === idx);
      });
      if (items[idx]) {
        items[idx].scrollIntoView({ block: "nearest" });
      }
    }

    async function runSearch(query) {
      if (!searchUrl) return;
      const category = getSelectedCategory();
      const exchange = getSelectedExchangeCode();
      dropdown.innerHTML = '<div class="wi-inst-state">Searching ' + category.toLowerCase() + ' instruments...</div>';
      dropdown.style.display = "block";
      searchInput.setAttribute("aria-expanded", "true");

      const url =
        searchUrl +
        "?category=" + encodeURIComponent(category) +
        "&exchange=" + encodeURIComponent(exchange) +
        "&q=" + encodeURIComponent((query || "").trim()) +
        "&limit=30";

      try {
        const res = await fetch(url, { credentials: "same-origin" });
        if (!res.ok) throw new Error("Search failed");
        const data = await res.json();
        lastResults = data.results || [];
        activeIdx = -1;
        dropdown.innerHTML = "";

        if (!lastResults.length) {
          dropdown.innerHTML = '<div class="wi-inst-state">No matching ' + category.toLowerCase() + ' instruments found.</div>';
          return;
        }

        lastResults.forEach(function (inst, idx) {
          instrumentCache.set(String(inst.id), inst);
          const optEl = document.createElement("div");
          optEl.className = "wi-inst-option";
          optEl.setAttribute("role", "option");

          const titleEl = document.createElement("div");
          titleEl.className = "wi-inst-option__title";
          titleEl.textContent = formatInstrumentInputLabel(inst, category);

          const subEl = document.createElement("div");
          subEl.className = "wi-inst-option__sub";
          subEl.textContent = formatInstrumentMetaLine(inst, category);

          optEl.appendChild(titleEl);
          optEl.appendChild(subEl);
          optEl.addEventListener("mousedown", function (e) {
            e.preventDefault();
            selectInstrument(inst);
          });
          optEl.addEventListener("mouseenter", function () {
            activeIdx = idx;
            highlightOption(activeIdx);
          });
          dropdown.appendChild(optEl);
        });
      } catch (err) {
        dropdown.innerHTML = '<div class="wi-inst-state wi-inst-state--error">Unable to load instruments. Please try again.</div>';
      }
    }

    searchInput.addEventListener("focus", function () {
      runSearch(searchInput.value);
    });

    searchInput.addEventListener("input", function () {
      window.clearTimeout(timer);
      if (!searchInput.value.trim() && instSel.value) {
        instSel.value = "";
        instSel.dispatchEvent(new Event("change", { bubbles: true }));
        if (clearBtn) clearBtn.style.display = "none";
        if (metaEl) metaEl.textContent = "";
      }
      timer = window.setTimeout(function () {
        runSearch(searchInput.value);
      }, 200);
    });

    searchInput.addEventListener("keydown", function (e) {
      if (dropdown.style.display === "none") return;
      const maxIdx = lastResults.length - 1;
      if (e.key === "ArrowDown") {
        e.preventDefault();
        activeIdx = activeIdx < maxIdx ? activeIdx + 1 : 0;
        highlightOption(activeIdx);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        activeIdx = activeIdx > 0 ? activeIdx - 1 : maxIdx;
        highlightOption(activeIdx);
      } else if (e.key === "Enter" && activeIdx >= 0 && lastResults[activeIdx]) {
        e.preventDefault();
        selectInstrument(lastResults[activeIdx]);
      } else if (e.key === "Escape") {
        closeDropdown();
      }
    });

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        clearLegInstrument(row, "");
        syncUnderlyingFromFirstLeg();
        updateEstimatedTotal();
        searchInput.focus();
      });
    }

    document.addEventListener("click", function (e) {
      if (!picker.contains(e.target)) {
        closeDropdown();
      }
    });

    syncLegCategoryUI(row);
  }

  function handleCategorySwitch() {
    const cat = getSelectedCategory();
    const allowedTypes = CATEGORY_ALLOWED_TYPES[cat] || [];
    syncCategoryFields(false);

    document.querySelectorAll("[data-leg-row]").forEach(function (row) {
      if (row.style.display === "none") return;
      const instSel = row.querySelector('select[name$="-instrument"]');
      if (instSel && instSel.value) {
        const inst = instrumentCache.get(String(instSel.value));
        if (inst && allowedTypes.length && !allowedTypes.includes(inst.instrument_type)) {
          clearLegInstrument(
            row,
            `Cleared '${inst.trading_symbol}' — not compatible with ${cat.toLowerCase()} category.`
          );
        }
      }
      syncLegCategoryUI(row);
    });

    syncUnderlyingFromFirstLeg();
    updateEstimatedTotal();
  }

  if (equityDirectionSelect) {
    equityDirectionSelect.addEventListener("change", function () {
      const dir = equityDirectionSelect.value;
      const firstRow = document.querySelector("[data-leg-row]");
      const leg1Side = firstRow ? firstRow.querySelector('select[name$="-transaction_type"]') : null;
      if (leg1Side && (dir === "BUY" || dir === "SELL")) {
        leg1Side.value = dir;
        leg1Side.dispatchEvent(new Event("change", { bubbles: true }));
      }
    });
  }

  if (categorySelect) {
    categorySelect.addEventListener("change", handleCategorySwitch);
  }

  if (exchangeSelect) {
    exchangeSelect.addEventListener("change", function () {
      document.querySelectorAll("[data-leg-row]").forEach(function (row) {
        const dropdown = row.querySelector(".wi-inst-dropdown");
        if (dropdown) dropdown.style.display = "none";
      });
    });
  }

  document.addEventListener("wi:leg-added", function (e) {
    if (e.detail && e.detail.row) {
      initLegInstrumentPicker(e.detail.row);
      updateEstimatedTotal();
    }
  });

  document.addEventListener("input", function (event) {
    if (!event.target || !event.target.name) return;
    if (
      event.target.name.endsWith("-recommended_quantity") ||
      event.target.name.endsWith("-entry_price_min") ||
      event.target.name.endsWith("-entry_price_max") ||
      event.target.name.endsWith("-target_price") ||
      event.target.name.endsWith("-stop_loss_price")
    ) {
      updateEstimatedTotal();
    }
  });

  document.addEventListener("change", function (event) {
    if (!event.target || !event.target.name) return;
    if (event.target.name.endsWith("-quantity_type")) {
      const row = event.target.closest("[data-leg-row]");
      convertLegQuantityOnTypeChange(row);
      updateEstimatedTotal();
    } else if (
      event.target.name.endsWith("-recommended_quantity") ||
      event.target.name.endsWith("-entry_price_min") ||
      event.target.name.endsWith("-entry_price_max")
    ) {
      updateEstimatedTotal();
    }
  });

  // Initial setup across all existing leg rows
  document.querySelectorAll("[data-leg-row]").forEach(initLegInstrumentPicker);
  syncCategoryFields(Boolean(expiryInput && expiryInput.value));
  syncUnderlyingFromFirstLeg();
  const firstRow = document.querySelector("[data-leg-row]");
  const leg1Inst = firstRow ? firstRow.querySelector('select[name$="-instrument"]') : null;
  if (leg1Inst && leg1Inst.value) {
    fetchMarketQuote(leg1Inst.value);
  } else {
    updateEstimatedTotal();
  }
})();
