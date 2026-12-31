(function () {
  const form = document.getElementById("wi-rec-authoring-form");
  if (!form) return;

  const searchUrl = form.dataset.searchUrl;
  const quoteUrlTpl = form.dataset.quoteUrlTpl;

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
  const targetLabel = document.getElementById("wi-target-label");
  const slLabel = document.getElementById("wi-sl-label");

  const quoteSummaryBar = document.getElementById("wi-quote-summary-bar");
  const quoteCompanyEl = document.getElementById("wi-quote-company");
  const quotePriceEl = document.getElementById("wi-quote-price");
  const quoteMetaEl = document.getElementById("wi-quote-meta");
  const tab2EquityBar = document.getElementById("wi-equity-tab2-bar");
  const tab2QuoteCompanyEl = document.getElementById("wi-tab2-quote-company");
  const tab2MarketSizeEl = document.getElementById("wi-tab2-market-size");
  const tab2QuoteMetaEl = document.getElementById("wi-tab2-quote-meta");
  const entryStartTimeInput = document.getElementById("id_entry_start_time");
  const entryEndTimeInput = document.getElementById("id_entry_end_time");
  const entryStartHint = document.getElementById("wi-entry-start-hint");
  const entryEndHint = document.getElementById("wi-entry-end-hint");
  const nextToRiskBtn = document.getElementById("wi-next-to-risk-btn");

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

  const legQuotes = new WeakMap();
  const instrumentCache = new Map();

  // Entry Min defaults only on an intentional selection in a new recommendation.
  const entryDefaults = new WeakMap();
  function prepareEntryDefault(row, instrumentId) {
    if (form.dataset.mode !== "create") return;
    const input = row.querySelector('input[name$="-entry_price_min"]');
    if (!input) return;
    const old = entryDefaults.get(row);
    if (old && old.id === String(instrumentId || "")) return;
    if (old && old.id !== String(instrumentId || "") && old.autoValue !== null &&
        !old.manual && input.value === old.autoValue) {
      input.value = "";
      input.dispatchEvent(new Event("change", { bubbles: true }));
    }
    entryDefaults.set(row, {
      id: String(instrumentId || ""), autoValue: null,
      manual: Boolean((old && old.manual) || input.value.trim() !== ""),
    });
  }

  function noteManualEntry(row) {
    if (!row || form.dataset.mode !== "create") return;
    const old = entryDefaults.get(row);
    if (old) old.manual = true;
    else entryDefaults.set(row, { id: "", autoValue: null, manual: true });
  }

  function applyEntryDefault(row, instrumentId, quote, isCurrent) {
    const state = entryDefaults.get(row);
    const input = row.querySelector('input[name$="-entry_price_min"]');
    if (!state || !input || !isCurrent() || state.id !== String(instrumentId) ||
        state.manual || input.value.trim() !== "" || !quote || quote.stale !== false) return false;
    const age = Date.now() - Date.parse(quote.timestamp);
    const value = String(quote.last_price);
    if (!Number.isFinite(age) || age < 0 || age > 120000 ||
        !/^\d+(?:\.\d{1,4})?$/.test(value) || !Number.isFinite(Number(value)) || Number(value) <= 0) return false;
    input.value = value;
    state.autoValue = input.value;
    input.dispatchEvent(new Event("change", { bubbles: true }));
    return true;
  }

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
      return `${inst.exchange_code || "NSE"} • ${inst.trading_symbol} • ${unitText}`;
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
      const cat = getSelectedCategory();
      const isEquity = cat === "EQUITY" || (m.inst && m.inst.instrument_type === "EQ");
      convEl.style.color = "";
      if (!m.hasInstrument) {
        convEl.textContent = isEquity
          ? "Select an equity stock and enter share quantity."
          : "Select an instrument to calculate lot/unit conversion.";
      } else if (!m.validMeta) {
        convEl.style.color = "#f59e0b";
        convEl.textContent = isEquity
          ? "Missing quantity unit metadata for selected instrument."
          : "Missing lot size or quantity unit metadata for selected instrument.";
      } else if (isEquity) {
        convEl.textContent = "Quantity: " + m.units + " " + m.quantityUnit;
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
      const cat = getSelectedCategory();
      const isEquity = cat === "EQUITY" || (m.inst && m.inst.instrument_type === "EQ");
      const sideSel = row.querySelector('select[name$="-transaction_type"]');
      const prodSel = row.querySelector('select[name$="-product_type"]');
      const minInput = row.querySelector('input[name$="-entry_price_min"]');
      const maxInput = row.querySelector('input[name$="-entry_price_max"]');
      const side = sideSel ? sideSel.value : "BUY";
      const prod = prodSel ? prodSel.value : "NRML";
      let qtyLabel = isEquity ? ("Qty " + m.qty) : (m.qty + " " + m.qtyType);
      if (m.validMeta) {
        if (isEquity) {
          qtyLabel = m.qty + " " + m.quantityUnit.toUpperCase();
        } else {
          qtyLabel = m.qtyType === "LOTS"
            ? m.qty + " LOTS (" + m.units + " " + m.quantityUnit + ")"
            : m.qty + " " + m.quantityUnit.toUpperCase() + (m.isWholeLotMultiple ? " (" + m.lots + " lots)" : "");
        }
      }
      const parts = [side, prod, qtyLabel];
      const minV = minInput ? minInput.value : "";
      const maxV = maxInput ? maxInput.value : "";
      if (minV || maxV) {
        parts.push("Entry: " + (minV || "\u2014") + "\u2013" + (maxV || "\u2014"));
      }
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
    let priced = 0;
    let stale = false;
    let manual = false;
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
      const selectedId = row.querySelector('select[name$="-instrument"]')?.value;
      const quote = legQuotes.get(row);
      const quotePrice = quote && quote.id === selectedId ? quote.price : null;
      const legPrice = pMin !== null ? pMin : (pMax !== null ? pMax : quotePrice);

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
          priced += 1;
          if (pMin !== null || pMax !== null) manual = true;
          else if (quote?.stale) stale = true;
        }
      }
    });

    if (strategyQtySummaryEl) {
      const legCount = legRows.length;
      const isEquityCat = getSelectedCategory() === "EQUITY";
      let summaryText = legCount + (legCount === 1 ? " leg configured" : " legs configured");
      if (isEquityCat) {
        if (totalUnits > 0) {
          summaryText += " \u2022 " + totalUnits + (totalUnits === 1 ? " share" : " shares");
        }
      } else if (lotsModeCount > 0 && unitsModeCount === 0) {
        summaryText += " \u2022 " + totalLots + " lot(s) (" + totalUnits + " units)";
      } else if (lotsModeCount === 0 && totalUnits > 0) {
        summaryText += " \u2022 " + totalUnits + " unit(s)";
      } else if (totalUnits > 0) {
        summaryText += " \u2022 " + totalLots + " lot(s) + units-mode (" + totalUnits + " total units)";
      }
      strategyQtySummaryEl.textContent = summaryText;
    }

    if (strategyTotalValueEl) {
      if (priced === legRows.length && totalEstVal > 0) {
        strategyTotalValueEl.textContent = formatINR(totalEstVal) +
          (stale ? " · Last known price (not live)" : manual ? " · Uses entry price" : "");
        if (stale) {
          delete strategyTotalValueEl.dataset.rawTotal;
          return;
        }
        strategyTotalValueEl.dataset.rawTotal = totalEstVal.toFixed(2);
      } else {
        strategyTotalValueEl.textContent = "—";
        delete strategyTotalValueEl.dataset.rawTotal;
      }
    }
  }

  function renumberEquityLegs() {
    const visibleRows = Array.from(document.querySelectorAll("[data-leg-row]")).filter(function (r) {
      return r.style.display !== "none";
    });
    visibleRows.forEach(function (row, index) {
      const legNum = String(index + 1);
      const legNumInput = row.querySelector('input[name$="-leg_number"]');
      if (legNumInput) {
        legNumInput.value = legNum;
        legNumInput.readOnly = true;
        legNumInput.tabIndex = -1;
      }
      const badge = row.querySelector("[data-leg-num-badge]");
      if (badge) badge.textContent = "LEG #" + legNum;
    });
  }

  function validateLegMinMax(row) {
    if (!row) return true;
    const minInput = row.querySelector('input[name$="-entry_price_min"]');
    const maxInput = row.querySelector('input[name$="-entry_price_max"]');
    const targetInput = row.querySelector('input[name$="-target_price"]');
    const slInput = row.querySelector('input[name$="-stop_loss_price"]');
    const qtyInput = row.querySelector('input[name$="-recommended_quantity"]');
    row.querySelectorAll(".wi-minmax-err").forEach(function (el) { el.remove(); });
    [minInput, maxInput, targetInput, slInput, qtyInput].forEach(function (el) {
      if (el) el.classList.remove("is-invalid");
    });

    let valid = true;
    function setErr(el, msg) {
      if (!el) return;
      el.classList.add("is-invalid");
      const err = document.createElement("span");
      err.className = "wi-field-error wi-minmax-err";
      err.textContent = msg;
      if (el.parentElement) el.parentElement.appendChild(err);
      valid = false;
    }

    const minVal = minInput && minInput.value.trim() !== "" ? Number(minInput.value) : null;
    const maxVal = maxInput && maxInput.value.trim() !== "" ? Number(maxInput.value) : null;
    const targetVal = targetInput && targetInput.value.trim() !== "" ? Number(targetInput.value) : null;
    const slVal = slInput && slInput.value.trim() !== "" ? Number(slInput.value) : null;
    const qtyVal = qtyInput && qtyInput.value.trim() !== "" ? Number(qtyInput.value) : null;

    if (qtyVal !== null && (isNaN(qtyVal) || qtyVal < 1)) {
      setErr(qtyInput, "Quantity must be at least 1.");
    }
    if (targetVal !== null && (isNaN(targetVal) || targetVal < 0)) {
      setErr(targetInput, "Target Point cannot be negative.");
    }
    if (slVal !== null && (isNaN(slVal) || slVal < 0)) {
      setErr(slInput, "Stop-Loss Point cannot be negative.");
    }
    if (minVal !== null && (isNaN(minVal) || minVal < 0)) {
      setErr(minInput, "Entry Min cannot be negative.");
    }
    if (maxVal !== null && (isNaN(maxVal) || maxVal < 0)) {
      setErr(maxInput, "Entry Max cannot be negative.");
    } else if (
      minVal !== null && maxVal !== null &&
      !isNaN(minVal) && !isNaN(maxVal) &&
      maxVal < minVal
    ) {
      setErr(maxInput, "Entry Max cannot be less than Entry Min.");
    }
    return valid;
  }

  function syncLegCategoryUI(row) {
    const cat = getSelectedCategory();
    const isEquity = cat === "EQUITY";

    const qtyTypeGroup = row.querySelector("[data-qty-type-group]");
    const qtyTypeSel = row.querySelector('select[name$="-quantity_type"]');
    if (qtyTypeGroup) {
      qtyTypeGroup.style.display = isEquity ? "none" : "";
    }
    if (qtyTypeSel) {
      if (isEquity) {
        qtyTypeSel.value = "UNITS";
        row.dataset.currentQtyType = "UNITS";
      } else if (!row.dataset.currentQtyType) {
        row.dataset.currentQtyType = qtyTypeSel.value === "UNITS" ? "UNITS" : "LOTS";
      }
    }
    const legNumInput = row.querySelector('input[name$="-leg_number"]');
    if (legNumInput) {
      legNumInput.readOnly = isEquity;
      legNumInput.tabIndex = isEquity ? -1 : 0;
    }
    updateLegConversionDisplay(row);

    const searchInput = row.querySelector(".wi-inst-search");
    if (searchInput) {
      searchInput.placeholder = CATEGORY_PLACEHOLDERS[cat] || "Search company or contract...";
    }
  }

  const exchangeRules = JSON.parse(document.getElementById("wi-category-exchanges")?.textContent || "{}");

  function syncExchangeOptions() {
    const allowed = exchangeRules[getSelectedCategory()];
    if (!exchangeSelect || !allowed) return;
    const options = Array.from(exchangeSelect.options);
    const current = getSelectedExchangeCode();
    for (const option of options) {
      option.hidden = option.disabled = !!option.value && !allowed.includes(option.text.trim().toUpperCase());
    }
    if (!allowed.includes(current)) {
      const next = allowed.map(code => options.find(o => o.text.trim().toUpperCase() === code)).find(Boolean);
      exchangeSelect.value = next?.value || "";
      exchangeSelect.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function syncCategoryFields(selectedInstHasExpiry) {
    syncExchangeOptions();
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

    if (targetLabel) {
      targetLabel.textContent = isEquity ? "Target Point" : "Strategy Target Point";
    }
    if (slLabel) {
      slLabel.textContent = isEquity ? "Stop-Loss Point" : "Strategy Stop-Loss Point";
    }
    if (entryStartHint) {
      entryStartHint.textContent = "Format: DD MMM YYYY • 24h HH:MM IST (e.g. 07 Dec 2026, 09:15 IST)";
    }
    if (entryEndHint) {
      entryEndHint.textContent = "Format: DD MMM YYYY • 24h HH:MM IST (e.g. 15 Jan 2027, 15:30 IST)";
    }

    document.querySelectorAll("[data-leg-row]").forEach(syncLegCategoryUI);
    renumberEquityLegs();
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

  async function fetchMarketQuote(instrumentId, targetRow) {
    if (!instrumentId || !quoteUrlTpl || !targetRow) return;
    const select = targetRow.querySelector('select[name$="-instrument"]');
    const state = { id: String(instrumentId), price: null };
    legQuotes.set(targetRow, state);
    const isCurrent = () => targetRow.isConnected && select && select.value === state.id &&
      legQuotes.get(targetRow) === state;
    const company = targetRow.querySelector("[data-leg-quote-company]");
    const price = targetRow.querySelector("[data-leg-market-size]");
    const meta = targetRow.querySelector("[data-leg-quote-meta]");
    function showRetry(message) {
      if (!meta) return;
      meta.textContent = message + " ";
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "wi-btn wi-btn--ghost wi-btn--sm";
      retry.textContent = "Retry quote";
      retry.onclick = () => fetchMarketQuote(instrumentId, targetRow);
      meta.appendChild(retry);
    }
    if (company) company.textContent = "";
    if (price) price.textContent = "Loading quote...";
    if (meta) meta.textContent = "";
    updateEstimatedTotal();

    try {
      const url = quoteUrlTpl.replace("/0/quote/", "/" + state.id + "/quote/");
      const res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
      if (!res.ok) throw new Error("Quote fetch failed");
      const { instrument: inst, quote, kite_admin_managed } = await res.json();
      if (!isCurrent()) return;
      if (String(inst.id) !== state.id) throw new Error("Quote symbol mismatch");
      const previous = instrumentCache.get(state.id) || {};
      instrumentCache.set(state.id, Object.assign({}, previous, inst));
      if (company) company.textContent = (inst.company_name || inst.trading_symbol) +
        " (" + inst.trading_symbol + ")";
      const units = inst.instrument_type === "EQ"
        ? "Unit: " + (inst.quantity_unit || "shares")
        : "Lot/Unit Size: " + (inst.lot_size || 1);
      const latest = quote ? Number(quote.last_price) : NaN;
      if (Number.isFinite(latest) && latest > 0) {
        state.price = latest;
        const quoteAge = Date.now() - Date.parse(quote.timestamp);
        state.stale = quote.stale !== false || !Number.isFinite(quoteAge) || quoteAge < 0 || quoteAge > 120000;
        if (!state.stale) applyEntryDefault(targetRow, state.id, quote, isCurrent);
        if (!state.stale) {
          setTimeout(function () {
            if (!isCurrent()) return;
            state.stale = true;
            if (meta) meta.textContent = meta.textContent.replace("Last traded price", "Last known price");
            updateEstimatedTotal();
          }, Math.max(0, Date.parse(quote.timestamp) + 120000 - Date.now()));
        }
        if (price) price.textContent = formatINR(latest) + " · " + units;
        if (meta) {
          const time = new Date(quote.timestamp).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" });
          meta.textContent = (state.stale ? "Last known price" : "Last traded price") +
            " · " + time + " IST · " + quote.provider;
        }
      } else {
        if (price) price.textContent = units;
        if (meta) {
          showRetry(kite_admin_managed
            ? "No analyst quote. Ask your platform administrator to check Kite, or enter an entry price to estimate."
            : "No quote. Enter an entry price to estimate.");
        }
      }
      updateEstimatedTotal();
    } catch (err) {
      if (!isCurrent()) return;
      if (price) price.textContent = "—";
      showRetry("Unable to load the market price.");
      updateEstimatedTotal();
    }
  }

  function clearLegInstrument(row, warnMsg) {
    legQuotes.delete(row);
    prepareEntryDefault(row, "");
    const company = row.querySelector("[data-leg-quote-company]");
    const price = row.querySelector("[data-leg-market-size]");
    const quoteMeta = row.querySelector("[data-leg-quote-meta]");
    if (company) company.textContent = "";
    if (price) price.textContent = "—";
    if (quoteMeta) quoteMeta.textContent = "";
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
    updateEstimatedTotal();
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
      prepareEntryDefault(row, inst.id);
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

      fetchMarketQuote(inst.id, row);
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
      if (!exchange) return;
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
        if (category !== getSelectedCategory() || exchange !== getSelectedExchangeCode()) return;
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
        const selected = row.querySelector('select[name$="-instrument"]');
        if (selected?.value && instrumentCache.get(selected.value)?.exchange_code !== getSelectedExchangeCode()) {
          clearLegInstrument(row, "Exchange changed. Select a matching instrument.");
        }
        const dropdown = row.querySelector(".wi-inst-dropdown");
        if (dropdown) dropdown.style.display = "none";
      });
    });
  }

  document.addEventListener("wi:leg-added", function (e) {
    if (e.detail && e.detail.row) {
      initLegInstrumentPicker(e.detail.row);
      syncLegCategoryUI(e.detail.row);
      renumberEquityLegs();
      updateEstimatedTotal();
    }
  });

  document.addEventListener("click", function (event) {
    if (event.target && event.target.closest && event.target.closest(".wi-remove-leg-js")) {
      setTimeout(function () {
        renumberEquityLegs();
        updateEstimatedTotal();
      }, 0);
    }
  });

  if (nextToRiskBtn) {
    nextToRiskBtn.addEventListener("click", function (event) {
      let allValid = true;
      document.querySelectorAll("[data-leg-row]").forEach(function (row) {
        if (row.style.display === "none") return;
        if (!validateLegMinMax(row)) allValid = false;
      });
      if (!allValid) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);
  }

  // Block typing '-' on non-negative number inputs
  form.addEventListener("keydown", function (event) {
    const t = event.target;
    if (t && t.tagName === "INPUT" && t.type === "number") {
      const minAttr = t.getAttribute("min");
      if (minAttr !== null && Number(minAttr) >= 0 && (event.key === "-" || event.key === "Subtract")) {
        event.preventDefault();
      }
    }
  });

  // Full cross-tab validation on form submit
  window.wiValidateRecommendationForm = function () {
    form.querySelectorAll(".wi-client-req-err").forEach(function (el) { el.remove(); });
    form.querySelectorAll(".is-invalid").forEach(function (el) { el.classList.remove("is-invalid"); });

    let firstInvalidEl = null;
    function addClientError(el, msg, containerEl) {
      if (!el) return;
      el.classList.add("is-invalid");
      const targetContainer = containerEl || el.parentElement;
      if (targetContainer) {
        const err = document.createElement("span");
        err.className = "wi-field-error wi-client-req-err";
        err.textContent = msg;
        targetContainer.appendChild(err);
      }
      if (!firstInvalidEl) firstInvalidEl = el;
    }

    // Tab 1 required fields
    const titleEl = document.getElementById("id_title");
    const riskLevelEl = document.getElementById("id_risk_level");
    const recTypeEl = document.getElementById("id_recommendation_type");
    if (titleEl && !titleEl.value.trim()) addClientError(titleEl, "Strategy title is required.");
    if (categorySelect && !categorySelect.value) addClientError(categorySelect, "Category is required.");
    if (exchangeSelect && !exchangeSelect.value) addClientError(exchangeSelect, "Exchange is required.");
    if (getSelectedCategory() !== "EQUITY") {
      if (strategyTypeSelect && !strategyTypeSelect.disabled && !strategyTypeSelect.value) {
        addClientError(strategyTypeSelect, "Strategy Bias / Type is required.");
      }
      if (validitySelect && !validitySelect.disabled && !validitySelect.value) {
        addClientError(validitySelect, "Validity is required.");
      }
    }
    if (riskLevelEl && !riskLevelEl.value) addClientError(riskLevelEl, "Risk Level is required.");
    if (recTypeEl && !recTypeEl.value) addClientError(recTypeEl, "Recommendation Type is required.");

    // Tab 2 required & non-negative checks across all visible legs
    document.querySelectorAll("[data-leg-row]").forEach(function (row) {
      if (row.style.display === "none") return;
      const instSel = row.querySelector('select[name$="-instrument"]');
      const instSearch = row.querySelector(".wi-inst-search");
      const qtyInput = row.querySelector('input[name$="-recommended_quantity"]');
      const minInput = row.querySelector('input[name$="-entry_price_min"]');
      const maxInput = row.querySelector('input[name$="-entry_price_max"]');
      const targetInput = row.querySelector('input[name$="-target_price"]');
      const slInput = row.querySelector('input[name$="-stop_loss_price"]');

      if (!instSel || !instSel.value) {
        addClientError(
          instSearch || instSel,
          "Instrument is required for each leg.",
          instSearch ? instSearch.closest(".wi-form-group") : null
        );
      }
      if (!qtyInput || !qtyInput.value.trim()) {
        addClientError(qtyInput, "Quantity is required.");
      }
      if (!minInput || !minInput.value.trim()) {
        addClientError(minInput, "Entry Min is required.");
      }
      if (!maxInput || !maxInput.value.trim()) {
        addClientError(maxInput, "Entry Max is required.");
      }
      if (!targetInput || !targetInput.value.trim()) {
        addClientError(targetInput, "Target Point is required.");
      }
      if (!slInput || !slInput.value.trim()) {
        addClientError(slInput, "Stop-Loss Point is required.");
      }
      if (!validateLegMinMax(row)) {
        const bad = row.querySelector(".is-invalid");
        if (bad && !firstInvalidEl) firstInvalidEl = bad;
      }
    });

    // Tab 3 checks
    const estCapEl = document.getElementById("id_estimated_capital");
    const visEl = document.getElementById("id_visibility");
    if (estCapEl && estCapEl.value.trim() !== "" && Number(estCapEl.value) < 0) {
      addClientError(estCapEl, "Estimated Capital cannot be negative.");
    }
    if (visEl && !visEl.value) {
      addClientError(visEl, "Visibility is required.");
    }
    const rangeErr = document.querySelector(".wi-date-range-err");
    if (rangeErr && !firstInvalidEl) {
      firstInvalidEl = document.getElementById("id_entry_end");
    }
    const timeErr = document.querySelector(".wi-time-format-err");
    if (timeErr && !firstInvalidEl) {
      const grp = timeErr.closest(".wi-form-group");
      const badTime = grp ? grp.querySelector(".wi-window-time-input") : null;
      firstInvalidEl = badTime || document.getElementById("id_entry_start_time");
    }

    if (firstInvalidEl) {
      const panel = firstInvalidEl.closest(".wi-tab-panel");
      if (panel && panel.id) {
        const tabBtn = document.querySelector(`.wi-tab-btn[data-tab-target="${panel.id}"]`);
        if (tabBtn) tabBtn.click();
      }
      setTimeout(function () {
        firstInvalidEl.focus();
        firstInvalidEl.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 30);
      return false;
    }
    return true;
  };

  document.addEventListener("input", function (event) {
    if (!event.target || !event.target.name) return;
    if (event.target.name.endsWith("-entry_price_min")) noteManualEntry(event.target.closest("[data-leg-row]"));
    if (
      event.target.name.endsWith("-recommended_quantity") ||
      event.target.name.endsWith("-entry_price_min") ||
      event.target.name.endsWith("-entry_price_max") ||
      event.target.name.endsWith("-target_price") ||
      event.target.name.endsWith("-stop_loss_price")
    ) {
      validateLegMinMax(event.target.closest("[data-leg-row]"));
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
      event.target.name.endsWith("-entry_price_max") ||
      event.target.name.endsWith("-target_price") ||
      event.target.name.endsWith("-stop_loss_price")
    ) {
      validateLegMinMax(event.target.closest("[data-leg-row]"));
      updateEstimatedTotal();
    }
  });

  // Initial setup across all existing leg rows
  document.querySelectorAll("[data-leg-row]").forEach(initLegInstrumentPicker);
  syncCategoryFields(Boolean(expiryInput && expiryInput.value));
  syncUnderlyingFromFirstLeg();
  let fetchedAnyLeg = false;
  document.querySelectorAll("[data-leg-row]").forEach(function (row) {
    const instSel = row.querySelector('select[name$="-instrument"]');
    if (instSel && instSel.value) {
      fetchedAnyLeg = true;
      fetchMarketQuote(instSel.value, row);
    }
  });
  if (!fetchedAnyLeg) {
    updateEstimatedTotal();
  }
})();
