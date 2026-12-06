(function () {
  const form = document.getElementById("wi-rec-authoring-form");
  if (!form) return;

  const searchUrl = form.dataset.searchUrl;
  const analyzeUrlTpl = form.dataset.analyzeUrlTpl;

  const categorySelect = document.getElementById("id_category");
  const exchangeSelect = document.getElementById("id_exchange");
  const hiddenUnderlying = document.getElementById("id_underlying_symbol");
  const underlyingSearch = document.getElementById("wi-underlying-search");
  const underlyingDropdown = document.getElementById("wi-underlying-dropdown");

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

  const quoteCompanyEl = document.getElementById("wi-quote-company");
  const quotePriceEl = document.getElementById("wi-quote-price");
  const quoteMetaEl = document.getElementById("wi-quote-meta");

  const strategyQtySummaryEl = document.getElementById("wi-strategy-qty-summary");
  const strategyTotalValueEl = document.getElementById("wi-strategy-total-value");

  let currentPrice = null;
  let currentLotSize = 1;
  let searchTimer = null;
  let instrumentCache = new Map();

  const MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function formatINR(val) {
    if (val === null || val === undefined || isNaN(val)) return "—";
    return "₹" + Number(val).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function formatISOToDDMMM YYYY(dateStr) {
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
    return opt ? opt.text.trim().toUpperCase() : "";
  }

  function updateEstimatedTotal() {
    const legRows = Array.from(document.querySelectorAll("[data-leg-row]")).filter(function (r) {
      return r.style.display !== "none";
    });

    let totalEstVal = 0;
    let hasPrice = false;
    let totalLots = 0;
    let totalUnits = 0;

    legRows.forEach(function (row) {
      const qtyInput = row.querySelector('input[name$="-recommended_quantity"]');
      const qtyTypeSel = row.querySelector('select[name$="-quantity_type"]');
      const minInput = row.querySelector('input[name$="-entry_price_min"]');
      const maxInput = row.querySelector('input[name$="-entry_price_max"]');

      const rawQty = qtyInput ? parseInt(qtyInput.value || "0", 10) : 1;
      const qty = isNaN(rawQty) || rawQty < 0 ? 0 : rawQty;
      const isLots = qtyTypeSel ? qtyTypeSel.value === "LOTS" : true;

      const pMin = minInput && minInput.value ? parseFloat(minInput.value) : null;
      const pMax = maxInput && maxInput.value ? parseFloat(maxInput.value) : null;
      const legPrice = pMin !== null ? pMin : (pMax !== null ? pMax : currentPrice);

      const effectiveUnits = isLots ? qty * Math.max(1, currentLotSize) : qty;
      if (isLots) {
        totalLots += qty;
        totalUnits += effectiveUnits;
      } else {
        totalUnits += qty;
      }

      if (legPrice !== null && !isNaN(legPrice) && effectiveUnits > 0) {
        totalEstVal += legPrice * effectiveUnits;
        hasPrice = true;
      }
    });

    if (strategyQtySummaryEl) {
      const legCount = legRows.length;
      let summaryText = legCount + (legCount === 1 ? " leg configured" : " legs configured");
      if (totalLots > 0) {
        summaryText += " • " + totalLots + " lot(s) (" + totalUnits + " units)";
      } else if (totalUnits > 0) {
        summaryText += " • " + totalUnits + " units";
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

  function syncCategoryFields(selectedInstHasExpiry) {
    if (!categorySelect) return;
    const cat = categorySelect.value;
    const isEquity = cat === "EQUITY";
    const isIndex = cat === "INDEX";
    const showExpiry = cat === "FUTURES" || cat === "OPTIONS" || (isIndex && Boolean(selectedInstHasExpiry));

    if (validityGroup && validitySelect) {
      validityGroup.style.display = isEquity ? "none" : "";
      validitySelect.disabled = isEquity;
      if (isEquity) {
        validitySelect.removeAttribute("required");
      }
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
      if (isEquity) {
        strategyTypeSelect.removeAttribute("required");
      }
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
    selectEl.dispatchEvent(new Event("change"));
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

      currentLotSize = parseInt(inst.lot_size || "1", 10) || 1;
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

  async function refreshUnderlyingDropdown(options) {
    if (!underlyingDropdown || !searchUrl) return;
    const opts = options || {};
    const category = categorySelect ? categorySelect.value : "";
    const exchange = getSelectedExchangeCode();
    const q = underlyingSearch ? underlyingSearch.value.trim() : "";

    const url =
      searchUrl +
      "?category=" + encodeURIComponent(category) +
      "&exchange=" + encodeURIComponent(exchange) +
      "&q=" + encodeURIComponent(q) +
      "&limit=60";

    try {
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) return;
      const data = await res.json();
      const results = data.results || [];
      instrumentCache.clear();

      const previousSymbol = hiddenUnderlying ? hiddenUnderlying.value.trim().toUpperCase() : "";
      underlyingDropdown.innerHTML = "";

      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = results.length
        ? "-- Select Stock / Underlying (" + results.length + ") --"
        : "No matching instruments in Master";
      underlyingDropdown.appendChild(placeholder);

      let matchedInst = null;
      results.forEach(function (inst) {
        instrumentCache.set(String(inst.id), inst);
        const opt = document.createElement("option");
        opt.value = String(inst.id);
        let label = (inst.company_name || inst.underlying_symbol) + " (" + inst.trading_symbol + ")";
        if (inst.expiry_date) label += " • Exp " + formatISOToDDMMM YYYY(inst.expiry_date);
        opt.textContent = label;
        opt.dataset.symbol = inst.underlying_symbol;
        underlyingDropdown.appendChild(opt);

        if (previousSymbol && (inst.underlying_symbol === previousSymbol || inst.trading_symbol === previousSymbol) && !matchedInst) {
          matchedInst = inst;
        }
      });

      if (matchedInst) {
        underlyingDropdown.value = String(matchedInst.id);
      } else if (opts.clearIfInvalid && hiddenUnderlying) {
        hiddenUnderlying.value = "";
        currentPrice = null;
        if (quoteCompanyEl) quoteCompanyEl.textContent = "Select an underlying stock";
        if (quotePriceEl) quotePriceEl.textContent = "—";
        if (quoteMetaEl) quoteMetaEl.textContent = "";
        updateEstimatedTotal();
      }
    } catch (err) {
      // Ignore transient network errors
    }
  }

  if (underlyingDropdown) {
    underlyingDropdown.addEventListener("change", function () {
      const inst = instrumentCache.get(String(underlyingDropdown.value));
      if (!inst) {
        if (hiddenUnderlying) hiddenUnderlying.value = "";
        currentPrice = null;
        updateEstimatedTotal();
        return;
      }
      if (hiddenUnderlying) {
        hiddenUnderlying.value = inst.underlying_symbol;
      }
      if (expiryInput && inst.expiry_date && categorySelect && categorySelect.value !== "EQUITY") {
        expiryInput.value = formatISOToDDMMM YYYY(inst.expiry_date);
      }
      syncCategoryFields(Boolean(inst.expiry_date));
      const firstRow = document.querySelector("[data-leg-row]");
      const leg1Inst = firstRow ? firstRow.querySelector('select[name$="-instrument"]') : null;
      ensureLegOption(leg1Inst, inst);
      fetchMarketQuote(inst.id);
    });
  }

  if (equityDirectionSelect) {
    equityDirectionSelect.addEventListener("change", function () {
      const dir = equityDirectionSelect.value;
      const firstRow = document.querySelector("[data-leg-row]");
      const leg1Side = firstRow ? firstRow.querySelector('select[name$="-transaction_type"]') : null;
      if (leg1Side && (dir === "BUY" || dir === "SELL")) {
        leg1Side.value = dir;
        leg1Side.dispatchEvent(new Event("change"));
      }
    });
  }

  if (underlyingSearch) {
    underlyingSearch.addEventListener("input", function () {
      window.clearTimeout(searchTimer);
      searchTimer = window.setTimeout(function () {
        refreshUnderlyingDropdown({ clearIfInvalid: false });
      }, 220);
    });
  }

  if (categorySelect) {
    categorySelect.addEventListener("change", function () {
      syncCategoryFields(false);
      refreshUnderlyingDropdown({ clearIfInvalid: true });
    });
  }

  if (exchangeSelect) {
    exchangeSelect.addEventListener("change", function () {
      refreshUnderlyingDropdown({ clearIfInvalid: true });
    });
  }

  // Listen to quantity, price, and instrument changes across all legs
  document.addEventListener("input", function (event) {
    if (!event.target || !event.target.name) return;
    if (
      event.target.name.endsWith("-recommended_quantity") ||
      event.target.name.endsWith("-entry_price_min") ||
      event.target.name.endsWith("-entry_price_max")
    ) {
      updateEstimatedTotal();
    }
  });
  document.addEventListener("change", function (event) {
    if (!event.target || !event.target.name) return;
    if (
      event.target.name.endsWith("-quantity_type") ||
      event.target.name.endsWith("-recommended_quantity") ||
      event.target.name.endsWith("-entry_price_min") ||
      event.target.name.endsWith("-entry_price_max")
    ) {
      updateEstimatedTotal();
    }
    if (event.target.name.endsWith("-instrument") && event.target.value) {
      const firstRow = document.querySelector("[data-leg-row]");
      if (firstRow && event.target === firstRow.querySelector('select[name$="-instrument"]')) {
        fetchMarketQuote(event.target.value);
      } else {
        updateEstimatedTotal();
      }
    }
  });

  // Initial setup
  syncCategoryFields(Boolean(expiryInput && expiryInput.value));
  refreshUnderlyingDropdown({ clearIfInvalid: false }).then(function () {
    if (underlyingDropdown && underlyingDropdown.value) {
      fetchMarketQuote(underlyingDropdown.value);
    } else {
      const firstRow = document.querySelector("[data-leg-row]");
      const leg1Inst = firstRow ? firstRow.querySelector('select[name$="-instrument"]') : null;
      if (leg1Inst && leg1Inst.value) {
        fetchMarketQuote(leg1Inst.value);
      }
    }
  });
})();
