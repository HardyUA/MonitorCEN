const state = {
  offset: 0,
  limit: 48,
  total: 0,
  items: [],
  searchTimer: null,
  lastCompareData: null,
  lastCompareQuery: "",
  tableSortCol: "unit_price",
  tableSortDir: "asc",
  staticMode: false,
  snapshot: null,
  statsData: null,
  selectedCategory: "",
  selectedSubcategory: "",
  selectedDiscountBrand: "",
  hideNonFoodEnabled: true,
  excludedCategories: [
    "Дім, іграшки та інше",
    "Побутова хімія та гігієна",
    "Товари для тварин",
  ],
  expandedCats: new Set(),
  cart: [],
  itemLookup: new Map(),
  budgetData: null,
  budgetStore: "all",
  budgetCarbSort: "kcal",
  budgetTableChoices: {},
  recipeSlotOverrides: {},
  glovoData: null,
  glovoLoaded: false,
  glovoLoading: false,
  glovoView: "dishes",
  glovoLimit: 48,
  glovoShown: 48,
  glovoSearchTimer: null,
  glovoFreeDelivery: false,
  glovoNoPrimeOnly: false,
  glovoHotOnly: false,
  puzataData: null,
  puzataLoaded: false,
  puzataLoading: false,
  puzataCategory: "",
  puzataLowKcal: false,
  puzataLimit: 48,
  puzataShown: 48,
  puzataSearchTimer: null,
};

const CART_STORAGE_KEY = "monitorcen_cart_v1";
const NONFOOD_STORAGE_KEY = "monitorcen_nonfood_v1";
const DEFAULT_EXCLUDED_NONFOOD = [
  "Дім, іграшки та інше",
  "Побутова хімія та гігієна",
  "Товари для тварин",
];

function loadNonFoodPrefs() {
  try {
    const raw = localStorage.getItem(NONFOOD_STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (typeof parsed.enabled === "boolean") state.hideNonFoodEnabled = parsed.enabled;
      if (Array.isArray(parsed.categories)) state.excludedCategories = parsed.categories;
    }
  } catch (_) {}
  syncNonFoodUI();
}

function saveNonFoodPrefs() {
  try {
    localStorage.setItem(
      NONFOOD_STORAGE_KEY,
      JSON.stringify({
        enabled: state.hideNonFoodEnabled,
        categories: state.excludedCategories,
      })
    );
  } catch (_) {}
  syncNonFoodUI();
}

function getActiveExcludedCategories() {
  return state.hideNonFoodEnabled ? state.excludedCategories : [];
}

function syncNonFoodUI() {
  const mainBtn = $("#foodOnlyChip");
  const gearBtn = $("#nonFoodSettingsBtn");
  const activeCount = state.excludedCategories.length;
  const isOn = state.hideNonFoodEnabled && activeCount > 0;
  if (mainBtn) {
    mainBtn.classList.toggle("active", isOn);
    mainBtn.textContent = isOn ? "🚫 Скрыть не-продукты: ВКЛ" : "🚫 Скрыть не-продукты: ВЫКЛ";
  }
  if (gearBtn) {
    gearBtn.textContent = `⚙️ Настроить (${activeCount}) ▾`;
  }
  $$(".nonfood-cat-chk").forEach((chk) => {
    chk.checked = state.excludedCategories.includes(chk.value);
  });
}

function loadCart() {
  try {
    const raw = localStorage.getItem(CART_STORAGE_KEY);
    state.cart = raw ? JSON.parse(raw) : [];
  } catch (_) {
    state.cart = [];
  }
  updateCartBadge();
}

function saveCart() {
  try {
    localStorage.setItem(CART_STORAGE_KEY, JSON.stringify(state.cart));
  } catch (_) {}
  updateCartBadge();
}

function cartKey(p) {
  return `${p.store}:${p.external_id}`;
}

function isInCart(p) {
  const k = cartKey(p);
  return state.cart.some((x) => x.key === k);
}

function updateCartBadge() {
  const el = $("#cartBadge");
  if (el) el.textContent = String(state.cart.reduce((acc, x) => acc + (x.qty || 1), 0));
}

function toggleCartItemByKey(key) {
  const idx = state.cart.findIndex((x) => x.key === key);
  if (idx >= 0) {
    state.cart.splice(idx, 1);
    saveCart();
    showToast("Удалено из списка покупок");
  } else {
    const prod = state.itemLookup.get(key);
    if (!prod) return;
    state.cart.push({
      key,
      store: prod.store,
      store_label: prod.store_label,
      title: prod.title,
      price: prod.price,
      old_price: prod.old_price || null,
      discount_pct: prod.discount_pct || 0,
      savings_uah: prod.savings_uah || 0,
      quantity_display: prod.quantity_display,
      unit_price: prod.unit_price,
      base_unit: prod.base_unit,
      product_url: prod.product_url || "",
      qty: 1,
      bought: false,
    });
    saveCart();
    showToast(`Добавлено в список: ${prod.title.slice(0, 42)}`);
  }
  // Sync button states across current DOM
  $$(`[data-cart-key="${CSS.escape(key)}"]`).forEach((btn) => {
    const inC = state.cart.some((x) => x.key === key);
    btn.classList.toggle("in-cart", inC);
    btn.textContent = inC ? "✓ В списке" : "+ В список";
  });
  renderCart();
}

function renderCart() {
  const summaryEl = $("#cartSummary");
  const groupsEl = $("#cartGroups");
  if (!summaryEl || !groupsEl) return;

  if (state.cart.length === 0) {
    summaryEl.textContent = "Список покупок пуст. Нажимайте «+ В список» на карточках акций или в сравнении цен.";
    groupsEl.innerHTML = "";
    return;
  }

  let totalSum = 0;
  let totalSavings = 0;
  let totalCount = 0;
  const byStore = {};
  for (const it of state.cart) {
    const q = it.qty || 1;
    totalCount += q;
    totalSum += it.price * q;
    totalSavings += (it.savings_uah || 0) * q;
    if (!byStore[it.store]) byStore[it.store] = [];
    byStore[it.store].push(it);
  }

  summaryEl.innerHTML = `В списке: <strong>${totalCount} шт.</strong> • Итого: <strong>${fmtPrice(totalSum)}</strong>${
    totalSavings > 0 ? ` • Экономия по акциям: <strong style="color:#34d399">−${fmtPrice(totalSavings)}</strong>` : ""
  }`;

  groupsEl.innerHTML = STORE_ORDER.filter((s) => byStore[s.id]?.length)
    .map((s) => {
      const list = byStore[s.id];
      const stSum = list.reduce((a, x) => a + x.price * (x.qty || 1), 0);
      const stSav = list.reduce((a, x) => a + (x.savings_uah || 0) * (x.qty || 1), 0);
      const rows = list
        .map((it) => {
          const link = it.product_url
            ? `<a href="${escapeHtml(it.product_url)}" target="_blank" rel="noopener noreferrer" style="color:inherit;text-decoration:none">${escapeHtml(it.title)} ↗</a>`
            : escapeHtml(it.title);
          return `
            <div class="cart-item-row ${it.bought ? "bought" : ""}">
              <input type="checkbox" class="cart-bought-chk" data-key="${escapeHtml(it.key)}" ${it.bought ? "checked" : ""} />
              <div>
                <div>${link}</div>
                <div style="font-size:11px;color:var(--muted)">${escapeHtml(it.quantity_display)} • ${fmtPrice(it.unit_price)} / ${escapeHtml(it.base_unit)}${it.discount_pct > 0 ? ` • -${it.discount_pct}%` : ""}</div>
              </div>
              <div class="qty-stepper">
                <button type="button" class="cart-qty-btn" data-key="${escapeHtml(it.key)}" data-delta="-1">−</button>
                <span>${it.qty || 1}</span>
                <button type="button" class="cart-qty-btn" data-key="${escapeHtml(it.key)}" data-delta="1">+</button>
              </div>
              <strong>${fmtPrice(it.price * (it.qty || 1))}</strong>
              <button type="button" class="btn btn-secondary btn-sm cart-del-btn" data-key="${escapeHtml(it.key)}">✕</button>
            </div>
          `;
        })
        .join("");

      return `
        <div class="cart-store-group">
          <div class="cart-store-head">
            <span class="store-pill ${s.id}">${escapeHtml(s.label)} (${list.length})</span>
            <span>Итого: <strong>${fmtPrice(stSum)}</strong>${stSav > 0 ? ` <small style="color:#34d399">(−${fmtPrice(stSav)})</small>` : ""}</span>
          </div>
          ${rows}
        </div>
      `;
    })
    .join("");

  $$(".cart-bought-chk").forEach((chk) => {
    chk.addEventListener("change", () => {
      const it = state.cart.find((x) => x.key === chk.dataset.key);
      if (it) {
        it.bought = chk.checked;
        saveCart();
        renderCart();
      }
    });
  });
  $$(".cart-qty-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const it = state.cart.find((x) => x.key === btn.dataset.key);
      if (!it) return;
      const next = (it.qty || 1) + Number(btn.dataset.delta);
      if (next <= 0) {
        state.cart = state.cart.filter((x) => x.key !== btn.dataset.key);
      } else {
        it.qty = next;
      }
      saveCart();
      renderCart();
    });
  });
  $$(".cart-del-btn").forEach((btn) => {
    btn.addEventListener("click", () => toggleCartItemByKey(btn.dataset.key));
  });
}

const GITHUB_ACTIONS_URL = "https://github.com/HardyUA/MonitorCEN/actions/workflows/pages.yml";

const STATIC_HEAD_NOUNS = [
  ["молоко", ["молок"]],
  ["масло", ["масл"]],
  ["олія", ["олі"]],
  ["кава", ["кава", "каво", "кофе"]],
  ["чай", ["чай", "чаю"]],
  ["сир", ["сир"]],
  ["сметана", ["сметан"]],
  ["кефір", ["кефір"]],
  ["йогурт", ["йогурт"]],
  ["вершки", ["вершк"]],
  ["філе", ["філе"]],
  ["курка", ["курк", "куряч"]],
  ["свинина", ["свинин", "свин"]],
  ["яловичина", ["ялович"]],
  ["ковбаса", ["ковбас"]],
  ["сосиски", ["сосиск"]],
  ["риба", ["риб", "лосос", "сьомг", "форел", "оселед", "скумбр", "тунец"]],
  ["яйця", ["яйц", "яєц"]],
  ["цукор", ["цукор"]],
  ["борошно", ["борошн"]],
  ["гречка", ["греч"]],
  ["рис", ["рис"]],
  ["макарони", ["макарон", "спагет"]],
  ["хліб", ["хліб", "батон"]],
  ["шоколад", ["шоколад"]],
  ["печиво", ["печив"]],
  ["пиво", ["пиво"]],
  ["вода", ["вода"]],
  ["сік", ["сік", "нектар"]],
  ["порошок", ["порошок", "гель для пран", "капсул"]],
  ["папір", ["папір"]],
  ["шампунь", ["шампун"]],
  ["томат", ["томат", "помідор"]],
  ["огірок", ["огір"]],
  ["картопля", ["картопл"]],
  ["яблука", ["яблук"]],
  ["банани", ["банан"]],
];

const STATIC_LIQUID_KW = [
  "молоко", "кефір", "ряжанк", "вершк", "йогурт", "олія",
  "вода", "сік", "нектар", "пиво", "напій", "кола", "пепсі",
];

function staticBuildQueryPlan(query) {
  const raw = (query || "").trim().toLowerCase();
  if (!raw) return { termGroups: [], excludeTerms: [], ukQueries: [] };
  const snap = state.snapshot || {};
  const brandsMap = snap.brands_map || {};
  const synonyms = snap.synonyms || {};
  const tokens = raw.match(/[а-яіїєґa-z0-9%.,'’-]+/gi) || [];

  const termGroups = [];
  const excludeTerms = [];
  const ukTokens = [];

  const hasButter = ["сливоч", "вершков", "селянськ", "82", "73", "72"].some((k) => raw.includes(k));
  const hasOil = ["подсолнеч", "раститель", "соняшник", "олія", "оливк"].some((k) => raw.includes(k));
  if (hasButter && !hasOil) excludeTerms.push("олія", "соняшник", "оливков");
  else if (hasOil && !hasButter) excludeTerms.push("вершков", "селянськ", "екстра 82");

  for (let i = 0; i < tokens.length; ) {
    if (i + 1 < tokens.length) {
      const bi = `${tokens[i]} ${tokens[i + 1]}`;
      if (brandsMap[bi]) {
        const [canon, aliases] = brandsMap[bi];
        termGroups.push(aliases);
        if (!ukTokens.includes(canon)) ukTokens.push(canon);
        i += 2;
        continue;
      }
    }
    const tok = tokens[i++];
    if (tok.length <= 1 && !/^\d+$/.test(tok)) continue;
    if (tok === "масло" && hasOil) continue;

    if (brandsMap[tok]) {
      const [canon, aliases] = brandsMap[tok];
      termGroups.push(aliases);
      if (!ukTokens.includes(canon)) ukTokens.push(canon);
      continue;
    }
    if (synonyms[tok]) {
      const [stems, ukWord] = synonyms[tok];
      termGroups.push(stems);
      if (!ukTokens.includes(ukWord)) ukTokens.push(ukWord);
      continue;
    }
    let prefixMatched = false;
    for (const [k, pair] of Object.entries(synonyms)) {
      if (k.length >= 4 && tok.length >= 4 && tok.slice(0, 5) === k.slice(0, 5)) {
        termGroups.push(pair[0]);
        if (!ukTokens.includes(pair[1])) ukTokens.push(pair[1]);
        prefixMatched = true;
        break;
      }
    }
    if (prefixMatched) continue;

    if (tok.endsWith("%")) {
      const num = tok.slice(0, -1);
      termGroups.push([tok, num, num.replace(".", ",")]);
      ukTokens.push(tok);
    } else if (/^\d+[.,]\d+$/.test(tok)) {
      const alt = tok.includes(".") ? tok.replace(".", ",") : tok.replace(",", ".");
      termGroups.push([tok, alt]);
      ukTokens.push(tok);
    } else {
      termGroups.push([tok]);
      ukTokens.push(tok);
    }
  }
  const ukQ = ukTokens.join(" ").trim() || raw;
  return { termGroups, excludeTerms, ukQueries: ukQ.toLowerCase() === raw ? [ukQ] : [ukQ, raw] };
}

function staticItemMatches(item, termGroups, excludeTerms) {
  const hay = item._search || `${item.title} ${item.brand || ""} ${item.category_unified}`.toLowerCase();
  for (const grp of termGroups) {
    if (!grp.some((t) => hay.includes(t))) return false;
  }
  for (const ex of excludeTerms) {
    if (hay.includes(ex)) return false;
  }
  return true;
}

function staticQueryDiscounts(opts) {
  const all = (state.snapshot && state.snapshot.items) || [];
  const plan = opts.q ? staticBuildQueryPlan(opts.q) : { termGroups: [], excludeTerms: [] };
  const storeSet = opts.stores && opts.stores.length ? new Set(opts.stores) : null;
  const excludedSet = new Set(opts.excludeCategories || []);

  const baseFiltered = all.filter((it) => {
    if (opts.promoOnly && !(it.is_promo || it.discount_pct > 0)) return false;
    if (storeSet && !storeSet.has(it.store)) return false;
    if (excludedSet.size > 0 && excludedSet.has(it.category_unified)) return false;
    if (opts.category && it.category_unified !== opts.category) return false;
    if (opts.subcategory && (it.subcategory || "Інше") !== opts.subcategory) return false;
    if (opts.baseUnit && it.base_unit !== opts.baseUnit) return false;
    if (opts.minDiscount > 0 && (it.discount_pct || 0) < opts.minDiscount) return false;
    if (opts.maxPrice > 0 && it.price > opts.maxPrice) return false;
    if (plan.termGroups.length || plan.excludeTerms.length) {
      if (!staticItemMatches(it, plan.termGroups, plan.excludeTerms)) return false;
    }
    return true;
  });

  // Compute top brands within the current category/subcategory scope
  const bCounts = new Map();
  for (const it of baseFiltered) {
    if (it.brand) bCounts.set(it.brand, (bCounts.get(it.brand) || 0) + 1);
  }
  const top_brands = [...bCounts.entries()]
    .sort((a, b) => (b[1] - a[1]) || a[0].localeCompare(b[0], "uk"))
    .slice(0, 18)
    .map(([name, count]) => ({ name, count }));

  const filtered = opts.brand
    ? baseFiltered.filter((it) => it.brand && it.brand.toLowerCase() === opts.brand.toLowerCase())
    : baseFiltered;

  const s = opts.sort || "discount_desc";
  filtered.sort((a, b) => {
    const da = a.discount_pct || 0;
    const db = b.discount_pct || 0;
    const sva = a.savings_uah || 0;
    const svb = b.savings_uah || 0;
    if (s === "discount_asc") return (da - db) || (a.unit_price - b.unit_price);
    if (s === "unit_price_asc") return (a.unit_price - b.unit_price) || (db - da);
    if (s === "unit_price_desc") return (b.unit_price - a.unit_price) || (db - da);
    if (s === "price_asc") return (a.price - b.price) || (a.unit_price - b.unit_price);
    if (s === "price_desc") return (b.price - a.price) || (db - da);
    if (s === "savings_desc") return (svb - sva) || (db - da);
    if (s === "savings_unit_desc") {
      const sa = a.old_unit_price ? a.old_unit_price - a.unit_price : 0;
      const sb = b.old_unit_price ? b.old_unit_price - b.unit_price : 0;
      return (sb - sa) || (db - da);
    }
    if (s === "title_asc") return a.title.localeCompare(b.title, "uk");
    if (s === "brand_asc") return (a.brand || "яяя").localeCompare(b.brand || "яяя", "uk");
    if (s === "updated_desc") return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
    return (db - da) || (svb - sva) || (a.unit_price - b.unit_price);
  });

  return {
    total: filtered.length,
    limit: opts.limit,
    offset: opts.offset,
    items: filtered.slice(opts.offset, opts.offset + opts.limit),
    top_brands,
  };
}

function staticExtractFat(title) {
  const m = title.match(/(\d+(?:[.,]\d+)?)\s*%/);
  return m ? parseFloat(m[1].replace(",", ".")) : null;
}

function staticFatCompat(a, b) {
  if (a === null || b === null) return true;
  const avg = (a + b) / 2;
  if (avg < 10) return Math.abs(a - b) <= 0.6;
  if (avg < 40) return Math.abs(a - b) <= 2.5;
  return Math.abs(a - b) <= 2.0;
}

function staticSubtype(title) {
  const t = title.toLowerCase();
  if (t.includes("молок")) {
    if (t.includes("згущен")) return "згущене";
    if (["кокосов", "мигдал", "вівсян", "соєв", "рослин"].some((k) => t.includes(k))) return "рослинне";
    if (t.includes("безлактоз")) return "безлактозне";
    if (t.includes("пряжен") || t.includes("топлен")) return "пряжене";
    if (t.includes("малюк") || t.includes("дитяч")) return "дитяче";
    return "молоко";
  }
  if (t.includes("масл") && !t.includes("олія")) {
    if (t.includes("шоколад") || t.includes("какао")) return "шоколадне";
    if (t.includes("топлен") || t.includes("гхі")) return "топлене";
    if (t.includes("бутерброд")) return "бутербродне";
    if (t.includes("знижен")) return "знижена жирність";
    return "вершкове";
  }
  if (t.includes("кава") || t.includes("кавов") || t.includes("кофе")) {
    if (t.includes("3в1") || t.includes("3 в 1") || t.includes("напій кавовий")) return "3в1";
    if (t.includes("капсул")) return "капсули";
    if (t.includes("дріп")) return "дріп";
    if (t.includes("зерн")) return "в зернах";
    if (t.includes("мелен")) return "мелена";
    if (t.includes("розчин") || t.includes("сублім")) return "розчинна";
    return "кава";
  }
  if (["куряч", "курк", "індич", "свинин", "ялович"].some((k) => t.includes(k))) {
    for (const [cut, lbl] of [["філе", "філе"], ["гомілк", "гомілка"], ["стегн", "стегно"], ["крил", "крило"], ["фарш", "фарш"]]) {
      if (t.includes(cut)) return lbl;
    }
  }
  if (t.includes("сир")) {
    if (t.includes("кисломолоч")) return "кисломолочний";
    if (t.includes("сирок") || t.includes("глазуров")) return "сирок";
    if (t.includes("плавлен")) return "плавлений";
    if (t.includes("моцарел")) return "моцарела";
    return "твердий";
  }
  if (t.includes("олія")) {
    if (t.includes("оливк")) return "оливкова";
    if (t.includes("нерафін")) return "нерафінована";
    return "рафінована";
  }
  return "general";
}

function staticUnitDim(item) {
  if (item.base_unit === "1 шт") return ["pcs", "1 шт"];
  const t = item.title.toLowerCase();
  if (STATIC_LIQUID_KW.some((k) => t.includes(k))) return ["liquid", "1 кг/л"];
  return item.base_unit === "1 л" ? ["vol", "1 л"] : ["mass", "1 кг"];
}

function staticCompare(q, selectedBrand, stores, baseUnit, promoOnly) {
  const snap = state.snapshot || {};
  const all = snap.items || [];
  const privSet = new Set(snap.private_labels || []);
  const plan = staticBuildQueryPlan(q);
  const storeSet = stores && stores.length ? new Set(stores) : null;

  const qComb = `${q} ${plan.ukQueries.join(" ")}`.toLowerCase();
  const qNouns = STATIC_HEAD_NOUNS.filter(([, stems]) => stems.some((s) => qComb.includes(s)));

  const relevant = all.filter((it) => {
    if (promoOnly && !(it.is_promo || it.discount_pct > 0)) return false;
    if (storeSet && !storeSet.has(it.store)) return false;
    if (baseUnit && it.base_unit !== baseUnit) return false;
    if (!staticItemMatches(it, plan.termGroups, plan.excludeTerms)) return false;
    const tLow = it.title.toLowerCase();
    if (["конструктор", "lego", "іграшк"].some((n) => tLow.includes(n))) return false;
    if (qNouns.length) {
      const subj = tLow.split(/\s+(?:з|із|зі|на|у|в)\s+/i)[0];
      if (!qNouns.some(([, stems]) => stems.some((s) => subj.includes(s)))) return false;
    }
    return true;
  });

  // Brand facets
  const bMap = new Map();
  for (const it of relevant) {
    if (!it.brand) continue;
    if (!bMap.has(it.brand)) bMap.set(it.brand, []);
    bMap.get(it.brand).push(it);
  }
  const brands = [...bMap.entries()].map(([brand, list]) => {
    list.sort((a, b) => a.unit_price - b.unit_price);
    const st = [...new Set(list.map((x) => x.store))].sort();
    return {
      brand,
      stores: st,
      stores_count: st.length,
      items_count: list.length,
      best_unit_price: list[0].unit_price,
      base_unit: list[0].base_unit,
      is_private_label: privSet.has(brand),
    };
  }).sort((a, b) => (b.stores_count - a.stores_count) || (a.is_private_label - b.is_private_label) || (b.items_count - a.items_count) || (a.best_unit_price - b.best_unit_price));

  const active = selectedBrand
    ? relevant.filter((x) => x.brand && x.brand.toLowerCase() === selectedBrand.toLowerCase())
    : relevant;
  active.sort((a, b) => (a.unit_price - b.unit_price) || (a.price - b.price));

  // Store leaders
  const dimCnt = {};
  for (const x of active) {
    const d = staticUnitDim(x)[0];
    dimCnt[d] = (dimCnt[d] || 0) + 1;
  }
  const domDim = Object.entries(dimCnt).sort((a, b) => b[1] - a[1])[0]?.[0];
  const leaderPool = domDim ? active.filter((x) => staticUnitDim(x)[0] === domDim) : active;
  const store_leaders = {};
  for (const it of leaderPool) {
    if (!store_leaders[it.store]) store_leaders[it.store] = it;
  }

  // Cross-store groups (strictly >= 2 stores)
  const finalize = (offers, groupTitle, unitDisp, brand, matchKind) => {
    const byStore = {};
    for (const o of [...offers].sort((a, b) => (a.unit_price - b.unit_price) || (a.price - b.price))) {
      if (!byStore[o.store]) byStore[o.store] = [];
      if (!byStore[o.store].some((x) => x.external_id === o.external_id)) byStore[o.store].push(o);
    }
    const keys = Object.keys(byStore);
    if (keys.length < 2) return null;
    const per_store_best = {};
    const extra_counts = {};
    for (const k of keys) {
      per_store_best[k] = byStore[k][0];
      extra_counts[k] = Math.max(0, byStore[k].length - 1);
    }
    const ranked = Object.values(per_store_best).sort((a, b) => a.unit_price - b.unit_price);
    const best = ranked[0];
    const worst = ranked[ranked.length - 1];
    const savings_per_unit = Math.max(0, Number((worst.unit_price - best.unit_price).toFixed(2)));
    const max_spread_pct = worst.unit_price > best.unit_price ? Math.round(((worst.unit_price - best.unit_price) / worst.unit_price) * 100) : 0;
    const uSet = new Set(ranked.map((x) => x.base_unit));
    return {
      group_title: groupTitle,
      brand,
      match_kind: matchKind,
      base_unit: uSet.size === 1 ? [...uSet][0] : unitDisp,
      best_store: best.store,
      best_store_label: best.store_label,
      best_unit_price: best.unit_price,
      worst_unit_price: worst.unit_price,
      savings_per_unit,
      max_spread_pct,
      stores_count: keys.length,
      per_store_best,
      extra_counts,
      offers: Object.values(byStore).flat().sort((a, b) => a.unit_price - b.unit_price),
    };
  };

  const bClusters = [];
  for (const it of active) {
    if (!it.brand || privSet.has(it.brand)) continue;
    const [dim, unitDisp] = staticUnitDim(it);
    const sub = staticSubtype(it.title);
    const fat = staticExtractFat(it.title);
    let found = bClusters.find((c) => c.brand === it.brand && c.dim === dim && c.sub === sub && staticFatCompat(fat, c.fat));
    if (found) {
      found.offers.push(it);
      if (found.fat === null && fat !== null) found.fat = fat;
    } else {
      bClusters.push({ brand: it.brand, dim, unitDisp, sub, fat, offers: [it] });
    }
  }

  const groups = [];
  for (const cl of bClusters) {
    const shortest = cl.offers.reduce((a, b) => (a.title.length <= b.title.length ? a : b)).title;
    const g = finalize(cl.offers, `${cl.brand} — ${shortest}`, cl.unitDisp, cl.brand, "brand");
    if (g) groups.push(g);
  }

  if (!selectedBrand && groups.length < 4) {
    const tMap = new Map();
    for (const it of active) {
      const [dim, unitDisp] = staticUnitDim(it);
      const sub = staticSubtype(it.title);
      const fat = staticExtractFat(it.title);
      const fatB = fat !== null ? Math.round(fat) : "";
      const head = STATIC_HEAD_NOUNS.find(([, st]) => st.some((s) => it.title.toLowerCase().includes(s)))?.[0] || it.category_unified;
      const key = `${head}|${dim}|${sub}|${fatB}`;
      if (!tMap.has(key)) tMap.set(key, { head, unitDisp, sub, fatB, offers: [] });
      tMap.get(key).offers.push(it);
    }
    const existingKeys = new Set(
      groups.map((g) => Object.values(g.per_store_best).map((x) => `${x.store}:${x.external_id}`).sort().join(","))
    );
    for (const cl of tMap.values()) {
      const lbl = `${cl.head[0].toUpperCase() + cl.head.slice(1)}${cl.fatB !== "" ? ` ${cl.fatB}%` : ""} — лучшие цены всех брендов`;
      const g = finalize(cl.offers, lbl, cl.unitDisp, null, "product_type");
      if (g) {
        const sig = Object.values(g.per_store_best).map((x) => `${x.store}:${x.external_id}`).sort().join(",");
        if (!existingKeys.has(sig)) groups.push(g);
      }
    }
  }

  groups.sort((a, b) => (a.match_kind === "brand" ? 0 : 1) - (b.match_kind === "brand" ? 0 : 1) || (b.stores_count - a.stores_count) || (b.max_spread_pct - a.max_spread_pct) || (a.best_unit_price - b.best_unit_price));

  return {
    query: q,
    uk_queries: plan.ukQueries,
    selected_brand: selectedBrand,
    total_items: active.length,
    store_leaders,
    brands,
    groups,
    items: active,
    live_errors: {},
  };
}

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function showToast(message, kind = "info") {
  const el = $("#toast");
  el.textContent = message;
  el.className = `toast ${kind}`;
  el.classList.remove("hidden");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.add("hidden"), 7000);
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtPrice(val) {
  return `${Number(val).toFixed(2)} ₴`;
}

function getSelectedStores() {
  return $$(".store-checks input:checked").map((el) => el.value);
}

async function fetchStats() {
  const data = state.staticMode ? state.snapshot.stats : await (await fetch("/api/stats")).json();

  // Render store status cards
  const container = $("#storeCards");
  container.innerHTML = data.stores
    .map((s) => {
      const statusText =
        s.last_status === "ok"
          ? `Обновлено: ${s.last_sync_at || "—"}`
          : s.last_status === "blocked"
          ? "Cloudflare — нужен импорт HTML"
          : s.last_status === "error"
          ? `Ошибка: ${escapeHtml(s.last_message).slice(0, 55)}`
          : "Ещё не обновлялось";
      const syncBtn = state.staticMode
        ? ""
        : `<button class="btn btn-secondary btn-sm sync-one-btn" data-store="${s.store}">Обновить</button>`;
      return `
        <div class="store-card">
          <div class="store-card-head">
            <span class="store-pill ${s.store}">${escapeHtml(s.store_label)}</span>
            ${syncBtn}
          </div>
          <div class="store-metrics">
            <div>Акций: <strong>${s.promo_items}</strong></div>
            <div>Всего: <strong>${s.total_items}</strong></div>
            <div>Макс: <strong>-${s.max_discount_pct}%</strong></div>
          </div>
          <div class="store-status" title="${escapeHtml(s.last_message)}">
            <span><span class="status-dot ${s.last_status}"></span>${statusText}</span>
          </div>
        </div>
      `;
    })
    .join("");

  $$(".sync-one-btn").forEach((btn) => {
    btn.addEventListener("click", () => runSync(btn.dataset.store, btn));
  });

  // Populate category select preserving selection
  state.statsData = data;
  renderCategorySelect();
  renderCatalogTree();
  renderSubcatBar();
}

function renderCategorySelect() {
  const data = state.statsData;
  const catSelect = $("#categorySelect");
  if (!data || !catSelect) return;
  const excludedSet = new Set(getActiveExcludedCategories());
  const visibleCats = data.categories.filter((c) => !excludedSet.has(c.name));
  const visibleTotal = visibleCats.reduce((acc, c) => acc + c.count, 0);
  const prevCat = state.selectedCategory || catSelect.value;
  catSelect.innerHTML =
    `<option value="">Все категории (${visibleTotal})</option>` +
    visibleCats
      .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count})</option>`)
      .join("");
  catSelect.value = excludedSet.has(prevCat) ? "" : prevCat;
}

function closeMobileCatalog() {
  $("#catalogSidebar")?.classList.remove("open");
  $("#catalogBackdrop")?.classList.add("hidden");
}

function selectCategory(cat, subcat = "") {
  state.selectedCategory = cat || "";
  state.selectedSubcategory = subcat || "";
  state.selectedDiscountBrand = "";
  if (cat) state.expandedCats.add(cat);
  const sel = $("#categorySelect");
  if (sel) sel.value = state.selectedCategory;
  renderCatalogTree();
  renderSubcatBar();
  renderActiveFilters();
  closeMobileCatalog();
  loadDiscounts(false);
}

function renderCatalogTree() {
  const treeEl = $("#catalogTree");
  const data = state.statsData;
  if (!treeEl || !data) return;

  const excludedSet = new Set(getActiveExcludedCategories());
  const cats = data.categories.filter((c) => !excludedSet.has(c.name));
  const visibleTotal = cats.reduce((acc, c) => acc + c.count, 0);

  const allActive = !state.selectedCategory ? "active" : "";
  const nodes = [
    `<button type="button" class="cat-btn ${allActive}" data-cat=""><span>Все категории</span><span class="cat-count">${visibleTotal}</span></button>`,
    ...cats.map((c) => {
      const isCatAct = state.selectedCategory === c.name && !state.selectedSubcategory;
      const isExpanded = state.expandedCats.has(c.name) || state.selectedCategory === c.name;
      const subs = c.subcategories || [];
      const hasSubs = subs.length > 1;
      const subHtml =
        hasSubs && isExpanded
          ? `<div class="subcat-list">${subs
              .map((sc) => {
                const isSubAct = state.selectedCategory === c.name && state.selectedSubcategory === sc.name;
                return `<button type="button" class="subcat-btn ${isSubAct ? "active" : ""}" data-cat="${escapeHtml(c.name)}" data-sub="${escapeHtml(sc.name)}"><span>${escapeHtml(sc.name)}</span><span class="cat-count">${sc.count}</span></button>`;
              })
              .join("")}</div>`
          : "";
      return `
        <div class="cat-node">
          <div class="cat-row">
            ${hasSubs ? `<button type="button" class="cat-toggle-btn" data-toggle-cat="${escapeHtml(c.name)}">${isExpanded ? "▾" : "▸"}</button>` : `<span style="width:22px"></span>`}
            <button type="button" class="cat-btn ${isCatAct ? "active" : ""}" data-cat="${escapeHtml(c.name)}">
              <span>${escapeHtml(c.name)}</span>
              <span class="cat-count">${c.count}</span>
            </button>
          </div>
          ${subHtml}
        </div>
      `;
    }),
  ];
  treeEl.innerHTML = nodes.join("");

  $$("#catalogTree .cat-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const c = btn.dataset.toggleCat;
      if (state.expandedCats.has(c)) state.expandedCats.delete(c);
      else state.expandedCats.add(c);
      renderCatalogTree();
    });
  });
  $$("#catalogTree .cat-btn").forEach((btn) => {
    btn.addEventListener("click", () => selectCategory(btn.dataset.cat, ""));
  });
  $$("#catalogTree .subcat-btn").forEach((btn) => {
    btn.addEventListener("click", () => selectCategory(btn.dataset.cat, btn.dataset.sub));
  });
}

function renderSubcatBar() {
  const bar = $("#subcatBar");
  if (!bar || !state.statsData) return;
  if (!state.selectedCategory) {
    bar.classList.add("hidden");
    bar.innerHTML = "";
    return;
  }
  const catObj = state.statsData.categories.find((c) => c.name === state.selectedCategory);
  const subs = catObj?.subcategories || [];
  if (subs.length <= 1) {
    bar.classList.add("hidden");
    bar.innerHTML = "";
    return;
  }
  bar.classList.remove("hidden");
  bar.innerHTML = [
    `<button type="button" class="subcat-chip ${!state.selectedSubcategory ? "active" : ""}" data-sub="">Все в «${escapeHtml(state.selectedCategory)}» (${catObj.count})</button>`,
    ...subs.map(
      (sc) =>
        `<button type="button" class="subcat-chip ${state.selectedSubcategory === sc.name ? "active" : ""}" data-sub="${escapeHtml(sc.name)}">${escapeHtml(sc.name)} (${sc.count})</button>`
    ),
  ].join("");
  $$("#subcatBar .subcat-chip").forEach((btn) => {
    btn.addEventListener("click", () => selectCategory(state.selectedCategory, btn.dataset.sub));
  });
}

function renderDiscountBrandsBar(topBrands) {
  const bar = $("#discountBrandBar");
  if (!bar) return;
  if (!topBrands || topBrands.length === 0) {
    bar.classList.add("hidden");
    bar.innerHTML = "";
    return;
  }
  bar.classList.remove("hidden");
  bar.innerHTML = [
    `<button type="button" class="subcat-chip ${!state.selectedDiscountBrand ? "active" : ""}" data-b="">Все бренды</button>`,
    ...topBrands.map(
      (b) =>
        `<button type="button" class="subcat-chip ${state.selectedDiscountBrand.toLowerCase() === b.name.toLowerCase() ? "active" : ""}" data-b="${escapeHtml(b.name)}">${escapeHtml(b.name)} (${b.count})</button>`
    ),
  ].join("");
  $$("#discountBrandBar .subcat-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.selectedDiscountBrand = btn.dataset.b || "";
      renderActiveFilters();
      loadDiscounts(false);
    });
  });
}

function renderActiveFilters() {
  const bar = $("#activeFiltersBar");
  if (!bar) return;
  const chips = [];
  if (state.selectedCategory) {
    const label = state.selectedSubcategory
      ? `${state.selectedCategory} › ${state.selectedSubcategory}`
      : state.selectedCategory;
    chips.push(`<button type="button" class="active-chip" data-clear="cat">${escapeHtml(label)} ✕</button>`);
  }
  if (state.selectedDiscountBrand) {
    chips.push(`<button type="button" class="active-chip" data-clear="brand">Бренд: ${escapeHtml(state.selectedDiscountBrand)} ✕</button>`);
  }
  const minD = Number($("#minDiscountRange")?.value || 0);
  if (minD > 0) {
    chips.push(`<button type="button" class="active-chip" data-clear="disc">Скидка ≥ ${minD}% ✕</button>`);
  }
  if (chips.length === 0) {
    bar.classList.add("hidden");
    bar.innerHTML = "";
    return;
  }
  chips.push(`<button type="button" class="active-chip reset" data-clear="all">Сбросить фильтры</button>`);
  bar.classList.remove("hidden");
  bar.innerHTML = chips.join("");
  $$("#activeFiltersBar .active-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.clear;
      if (k === "cat" || k === "all") {
        state.selectedCategory = "";
        state.selectedSubcategory = "";
        $("#categorySelect").value = "";
      }
      if (k === "brand" || k === "all") state.selectedDiscountBrand = "";
      if (k === "disc" || k === "all") {
        $("#minDiscountRange").value = "0";
        $("#minDiscountVal").textContent = "0%";
        $("#hotDealsChip")?.classList.remove("active");
      }
      if (k === "all") {
        $("#discountSearch").value = "";
        $("#baseUnitSelect").value = "";
        $("#maxPriceInput").value = "";
      }
      renderCategorySelect();
      renderCatalogTree();
      renderSubcatBar();
      renderActiveFilters();
      loadDiscounts(false);
    });
  });
}

function renderProductCard(p) {
  const key = cartKey(p);
  state.itemLookup.set(key, p);
  const inC = isInCart(p);
  const imgInner = p.image_url
    ? `<img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.title)}" loading="lazy" />`
    : `<div style="color:#64748b;font-size:12px;">Нет фото</div>`;
  const imgHtml = p.product_url
    ? `<a class="card-media-link" href="${escapeHtml(p.product_url)}" target="_blank" rel="noopener noreferrer">${imgInner}</a>`
    : imgInner;
  const discountHtml =
    p.discount_pct > 0 ? `<span class="discount-badge">-${p.discount_pct}%</span>` : "";
  const oldPriceHtml =
    p.old_price && p.old_price > p.price
      ? `<span class="price-old">${fmtPrice(p.old_price)}</span>`
      : "";
  const untilHtml = p.promo_until ? `<span>до ${escapeHtml(p.promo_until)}</span>` : "";
  const linkOpen = p.product_url
    ? `<a class="card-title" href="${escapeHtml(p.product_url)}" target="_blank" rel="noopener noreferrer">`
    : `<span class="card-title">`;
  const linkClose = p.product_url ? `</a>` : `</span>`;
  const storeBtnHtml = p.product_url
    ? `<a class="product-link-btn" href="${escapeHtml(p.product_url)}" target="_blank" rel="noopener noreferrer">В ${escapeHtml(p.store_label)} ↗</a>`
    : "";
  const subLabel = p.subcategory && p.subcategory !== "Інше" ? p.subcategory : p.category_unified;

  return `
    <article class="product-card">
      <div class="card-media">
        <span class="store-pill ${p.store}">${escapeHtml(p.store_label)}</span>
        ${discountHtml}
        ${imgHtml}
      </div>
      <div class="card-body">
        <div class="card-cat">
          <span>${escapeHtml(subLabel)}</span>
          ${untilHtml}
        </div>
        ${linkOpen}${escapeHtml(p.title)}${linkClose}
        <div class="card-prices">
          <span class="price-now">${fmtPrice(p.price)}</span>
          ${oldPriceHtml}
        </div>
        <div class="unit-box">
          <span>${escapeHtml(p.quantity_display)}</span>
          <strong>${fmtPrice(p.unit_price)} / ${escapeHtml(p.base_unit)}</strong>
        </div>
        <div class="card-actions-row">
          ${storeBtnHtml}
          <button type="button" class="add-cart-btn ${inC ? "in-cart" : ""}" data-cart-key="${escapeHtml(key)}">${inC ? "✓ В списке" : "+ В список"}</button>
        </div>
      </div>
    </article>
  `;
}

function getCurrentDiscountFilters() {
  const stores = getSelectedStores();
  const category = state.selectedCategory || $("#categorySelect").value;
  const subcategory = state.selectedSubcategory;
  const brand = state.selectedDiscountBrand;
  const baseUnit = $("#baseUnitSelect").value;
  const maxPriceRaw = $("#maxPriceInput").value.trim();
  const maxPrice = maxPriceRaw && Number(maxPriceRaw) > 0 ? Number(maxPriceRaw) : 0;
  const q = $("#discountSearch").value.trim();
  const excludeCategories = getActiveExcludedCategories();
  const minDiscount = Number($("#minDiscountRange").value || 0);
  const sort = $("#sortSelect").value;

  const params = new URLSearchParams({
    min_discount: String(minDiscount),
    sort,
    promo_only: "true",
  });
  if (stores.length > 0) params.set("stores", stores.join(","));
  if (category) params.set("category", category);
  if (subcategory) params.set("subcategory", subcategory);
  if (brand) params.set("brand", brand);
  if (excludeCategories.length > 0) params.set("exclude_categories", excludeCategories.join("|"));
  if (baseUnit) params.set("base_unit", baseUnit);
  if (maxPrice > 0) params.set("max_price", String(maxPrice));
  if (q) params.set("q", q);

  const activeFilters = {};
  if (stores.length > 0) activeFilters.stores = stores;
  if (category) activeFilters.category = category;
  if (subcategory) activeFilters.subcategory = subcategory;
  if (brand) activeFilters.brand = brand;
  if (excludeCategories.length > 0) activeFilters.exclude_categories = excludeCategories;
  if (baseUnit) activeFilters.base_unit = baseUnit;
  if (minDiscount > 0) activeFilters.min_discount = minDiscount;
  if (maxPrice > 0) activeFilters.max_price = maxPrice;
  if (q) activeFilters.q = q;
  if (sort) activeFilters.sort = sort;

  return {
    stores,
    category,
    subcategory,
    brand,
    excludeCategories,
    baseUnit,
    minDiscount,
    maxPrice,
    q,
    sort,
    params,
    activeFilters,
  };
}

function formatItemForLlmJson(it) {
  const entry = {
    store: it.store_label || it.store,
    title: it.title,
    category: it.category_unified,
  };
  if (it.subcategory) entry.subcategory = it.subcategory;
  if (it.brand) entry.brand = it.brand;
  entry.price = it.price;
  if (it.old_price !== null && it.old_price !== undefined) entry.old_price = it.old_price;
  if (it.discount_pct) entry.discount_pct = it.discount_pct;
  if (it.quantity_display) entry.qty = it.quantity_display;
  entry.unit_price = it.unit_price;
  entry.base_unit = it.base_unit;
  if (it.promo_until) entry.valid_until = it.promo_until;
  if (it.product_url) entry.url = it.product_url;
  return entry;
}

function triggerJsonDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function exportDiscountsJson() {
  const filters = getCurrentDiscountFilters();
  const btn = $("#exportPromosJsonBtn");
  const today = new Date().toISOString().slice(0, 10);
  const filename = `monitorcen_promos_${today}.json`;

  if (btn) btn.disabled = true;
  try {
    if (state.staticMode) {
      const res = staticQueryDiscounts({
        stores: filters.stores,
        category: filters.category,
        subcategory: filters.subcategory,
        brand: filters.brand,
        excludeCategories: filters.excludeCategories,
        baseUnit: filters.baseUnit,
        minDiscount: filters.minDiscount,
        maxPrice: filters.maxPrice,
        q: filters.q,
        promoOnly: true,
        sort: filters.sort,
        limit: 100000,
        offset: 0,
      });
      const payload = {
        exported_at: new Date().toISOString(),
        source: "MonitorCEN",
        filters: filters.activeFilters,
        total: res.items.length,
        items: res.items.map(formatItemForLlmJson),
      };
      const blob = new Blob([JSON.stringify(payload, null, 2)], {
        type: "application/json;charset=utf-8",
      });
      triggerJsonDownload(blob, filename);
      showToast(`Скачано ${res.items.length} акционных товаров в JSON`);
    } else {
      const res = await fetch(`/api/discounts/export?${filters.params.toString()}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      triggerJsonDownload(blob, filename);
      showToast(`Скачано ${state.total} акционных товаров в JSON`);
    }
  } catch (err) {
    showToast(`Не удалось скачать JSON: ${err.message || err}`, "warn");
  } finally {
    if (btn) btn.disabled = state.total === 0;
  }
}

async function loadDiscounts(append = false) {
  if (!append) {
    state.offset = 0;
    state.items = [];
  }

  const filters = getCurrentDiscountFilters();
  const params = new URLSearchParams(filters.params);
  params.set("limit", String(state.limit));
  params.set("offset", String(state.offset));

  let data;
  if (state.staticMode) {
    data = staticQueryDiscounts({
      stores: filters.stores,
      category: filters.category,
      subcategory: filters.subcategory,
      brand: filters.brand,
      excludeCategories: filters.excludeCategories,
      baseUnit: filters.baseUnit,
      minDiscount: filters.minDiscount,
      maxPrice: filters.maxPrice,
      q: filters.q,
      promoOnly: true,
      sort: filters.sort,
      limit: state.limit,
      offset: state.offset,
    });
  } else {
    const res = await fetch(`/api/discounts?${params.toString()}`);
    data = await res.json();
  }
  state.total = data.total;
  state.items = append ? state.items.concat(data.items) : data.items;

  if (!append) {
    renderDiscountBrandsBar(data.top_brands || []);
    renderActiveFilters();
  }

  $("#discountsCount").textContent =
    data.total > 0
      ? `Найдено акций: ${data.total} (показано ${state.items.length})`
      : "Акции не найдены. Ослабьте фильтры или выберите другую категорию.";

  const exportBtn = $("#exportPromosJsonBtn");
  if (exportBtn) {
    exportBtn.disabled = data.total === 0;
    exportBtn.textContent = data.total > 0 ? `📥 Скачать JSON (${data.total})` : "📥 Скачать JSON";
  }

  $("#discountsGrid").innerHTML = state.items.map(renderProductCard).join("");
  $$("#discountsGrid .add-cart-btn").forEach((btn) => {
    btn.addEventListener("click", () => toggleCartItemByKey(btn.dataset.cartKey));
  });

  const loadMoreBtn = $("#loadMoreBtn");
  if (state.items.length < state.total) {
    loadMoreBtn.classList.remove("hidden");
  } else {
    loadMoreBtn.classList.add("hidden");
  }
}

async function runSync(store = "all", btnEl = null) {
  if (state.staticMode) {
    window.open(GITHUB_ACTIONS_URL, "_blank", "noopener");
    return;
  }
  const targetBtn = btnEl || $("#syncAllBtn");
  const prevText = targetBtn.textContent;
  targetBtn.disabled = true;
  targetBtn.textContent = "Обновление...";
  try {
    const res = await fetch(`/api/sync?store=${encodeURIComponent(store)}`, {
      method: "POST",
    });
    const results = await res.json();
    const summary = results
      .map((r) => `${r.store_label}: ${r.message || r.status}`)
      .join(" | ");
    const hasBlock = results.some((r) => r.status === "blocked");
    const hasErr = results.some((r) => r.status === "error");
    showToast(summary, hasErr ? "error" : hasBlock ? "warn" : "info");
    await fetchStats();
    await loadDiscounts(false);
  } catch (err) {
    showToast(`Ошибка сети при обновлении: ${err}`, "error");
  } finally {
    targetBtn.disabled = false;
    targetBtn.textContent = prevText;
  }
}

async function uploadAtbHtml(file) {
  const fd = new FormData();
  fd.append("file", file);
  showToast("Импорт HTML-файла АТБ...", "info");
  try {
    const res = await fetch("/api/import-html", { method: "POST", body: fd });
    const data = await res.json();
    showToast(`АТБ: ${data.message}`, data.status === "ok" ? "info" : "error");
    await fetchStats();
    await loadDiscounts(false);
  } catch (err) {
    showToast(`Ошибка загрузки файла: ${err}`, "error");
  }
}

const STORE_ORDER = [
  { id: "silpo", label: "Сільпо" },
  { id: "atb", label: "АТБ" },
  { id: "ekomarket", label: "ЕКО-маркет" },
];

function renderStoreSlot(storeId, storeLabel, offer, isBest, extraCount = 0) {
  if (!offer) {
    return `
      <div class="store-slot empty">
        <div class="slot-head">
          <span class="store-pill ${storeId}">${escapeHtml(storeLabel)}</span>
        </div>
        <div class="slot-extra">Нет аналогичного предложения</div>
      </div>
    `;
  }
  const statusBadge =
    offer.discount_pct > 0
      ? `<span class="badge-promo">Акция -${offer.discount_pct}%</span>`
      : `<span class="badge-regular">Обычная цена</span>`;
  const titleHtml = offer.product_url
    ? `<a class="slot-title" href="${escapeHtml(offer.product_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(offer.title)}</a>`
    : `<span class="slot-title">${escapeHtml(offer.title)}</span>`;
  const oldHtml =
    offer.old_price && offer.old_price > offer.price
      ? `<span class="price-old">${fmtPrice(offer.old_price)}</span>`
      : "";
  const key = cartKey(offer);
  state.itemLookup.set(key, offer);
  const inC = isInCart(offer);
  const extraHtml =
    extraCount > 0 ? `<div class="slot-extra">+ ещё ${extraCount} фасовк. в этом магазине</div>` : "";
  const linkBtn = offer.product_url
    ? `<a class="slot-link-btn" href="${escapeHtml(offer.product_url)}" target="_blank" rel="noopener noreferrer">На сайт ${escapeHtml(storeLabel)} ↗</a>`
    : "";

  return `
    <div class="store-slot ${isBest ? "best" : ""}">
      <div class="slot-head">
        <span class="store-pill ${storeId}">${escapeHtml(storeLabel)}</span>
        ${statusBadge}
      </div>
      ${titleHtml}
      <div class="slot-price-row">
        <span><strong>${fmtPrice(offer.price)}</strong> ${oldHtml} <small style="color:var(--muted)">(${escapeHtml(offer.quantity_display)})</small></span>
      </div>
      <div class="slot-price-row">
        <span class="slot-unit">${fmtPrice(offer.unit_price)} / ${escapeHtml(offer.base_unit)}</span>
        ${isBest ? `<span style="font-size:11px;color:#34d399;font-weight:700">★ Выгоднее</span>` : ""}
      </div>
      ${extraHtml}
      <div class="card-actions-row">
        ${linkBtn}
        <button type="button" class="add-cart-btn ${inC ? "in-cart" : ""}" data-cart-key="${escapeHtml(key)}">${inC ? "✓ В списке" : "+ В список"}</button>
      </div>
    </div>
  `;
}

function getCompareStores() {
  return $$(".compare-store-checks input:checked").map((el) => el.value);
}

function sortCompareGroups(groups, mode) {
  const arr = [...groups];
  if (mode === "spread_desc") {
    arr.sort((a, b) => b.max_spread_pct - a.max_spread_pct || b.savings_per_unit - a.savings_per_unit);
  } else if (mode === "savings_unit_desc") {
    arr.sort((a, b) => b.savings_per_unit - a.savings_per_unit || b.max_spread_pct - a.max_spread_pct);
  } else if (mode === "best_unit_asc") {
    arr.sort((a, b) => a.best_unit_price - b.best_unit_price);
  } else if (mode === "best_unit_desc") {
    arr.sort((a, b) => b.best_unit_price - a.best_unit_price);
  } else if (mode === "best_price_asc") {
    const minSticker = (g) => Math.min(...Object.values(g.per_store_best || {}).map((x) => x.price));
    arr.sort((a, b) => minSticker(a) - minSticker(b));
  } else if (mode === "stores_desc") {
    arr.sort((a, b) => b.stores_count - a.stores_count || b.max_spread_pct - a.max_spread_pct);
  } else if (mode === "title_asc") {
    arr.sort((a, b) => (a.brand || a.group_title).localeCompare(b.brand || b.group_title, "uk"));
  }
  return arr;
}

function sortCompareItems(items, col, dir) {
  const mult = dir === "desc" ? -1 : 1;
  return [...items].sort((a, b) => {
    if (col === "price") return (a.price - b.price) * mult;
    if (col === "unit_price") return (a.unit_price - b.unit_price) * mult;
    if (col === "discount") return ((a.discount_pct || 0) - (b.discount_pct || 0)) * mult;
    if (col === "store") return a.store_label.localeCompare(b.store_label, "uk") * mult;
    if (col === "brand") return (a.brand || "яяя").localeCompare(b.brand || "яяя", "uk") * mult;
    if (col === "title") return a.title.localeCompare(b.title, "uk") * mult;
    return (a.unit_price - b.unit_price) * mult;
  });
}

function updateTableHeaderIndicators() {
  $$(".compare-table th.sortable").forEach((th) => {
    const isAct = th.dataset.sortCol === state.tableSortCol;
    th.classList.toggle("active", isAct);
    const arrow = th.querySelector(".sort-arrow");
    if (arrow) {
      arrow.textContent = isAct ? (state.tableSortDir === "asc" ? "▲" : "▼") : "";
    }
  });
}

function renderCompareResults() {
  const data = state.lastCompareData;
  if (!data) return;

  const groupSort = $("#compareGroupSort").value;
  const sortedGroups = sortCompareGroups(data.groups || [], groupSort);

  // 3. Cross-store comparison groups (strictly >= 2 different stores!)
  const groupsSection = $("#compareGroupsSection");
  const groupsEl = $("#compareGroups");
  if (sortedGroups.length > 0) {
    groupsSection.classList.remove("hidden");
    groupsEl.innerHTML = sortedGroups
      .slice(0, 18)
      .map((g) => {
        const spreadHtml =
          g.max_spread_pct > 0
            ? `<span class="winner-badge">Выгоднее в ${escapeHtml(g.best_store_label)} на ${g.max_spread_pct}% (−${fmtPrice(g.savings_per_unit)} / ${escapeHtml(g.base_unit)})</span>`
            : `<span class="winner-badge">Лучшая цена: ${fmtPrice(g.best_unit_price)} / ${escapeHtml(g.base_unit)}</span>`;

        const matrixHtml = STORE_ORDER.map((s) => {
          const off = (g.per_store_best || {})[s.id] || null;
          const extra = (g.extra_counts || {})[s.id] || 0;
          const isBest = Boolean(off && s.id === g.best_store);
          return renderStoreSlot(s.id, s.label, off, isBest, extra);
        }).join("");

        return `
          <div class="group-card">
            <div class="group-head">
              <strong>${escapeHtml(g.group_title)}</strong>
              ${spreadHtml}
            </div>
            <div class="store-matrix">${matrixHtml}</div>
          </div>
        `;
      })
      .join("");
  } else {
    groupsSection.classList.add("hidden");
    groupsEl.innerHTML = "";
  }

  // 4. Flat table of all matching offers (sortable)
  const tableWrap = $("#compareTableWrap");
  const sortedItems = sortCompareItems(data.items || [], state.tableSortCol, state.tableSortDir);
  updateTableHeaderIndicators();

  if (sortedItems.length > 0) {
    tableWrap.classList.remove("hidden");
    $("#compareTableBody").innerHTML = sortedItems
      .map((o) => {
        const titleHtml = o.product_url
          ? `<a href="${escapeHtml(o.product_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(o.title)}</a>`
          : escapeHtml(o.title);
        const statusHtml =
          o.discount_pct > 0
            ? `<span class="badge-promo">-${o.discount_pct}%</span>`
            : `<span class="badge-regular">Обычная</span>`;
        const linkCell = o.product_url
          ? `<a class="table-link-btn" href="${escapeHtml(o.product_url)}" target="_blank" rel="noopener noreferrer">В магазин ↗</a>`
          : "—";
        return `
          <tr>
            <td><span class="store-pill ${o.store}">${escapeHtml(o.store_label)}</span></td>
            <td>${escapeHtml(o.brand || "—")}</td>
            <td>${titleHtml}</td>
            <td>${escapeHtml(o.quantity_display)}</td>
            <td><strong>${fmtPrice(o.price)}</strong>${o.old_price ? ` <span class="price-old">${fmtPrice(o.old_price)}</span>` : ""}</td>
            <td style="color:#34d399;font-weight:700">${fmtPrice(o.unit_price)} / ${escapeHtml(o.base_unit)}</td>
            <td>${statusHtml}</td>
            <td>${linkCell}</td>
          </tr>
        `;
      })
      .join("");
  } else {
    tableWrap.classList.add("hidden");
  }
}

async function runCompare(query, selectedBrand = null, forceLive = null) {
  const q = query.trim();
  if (q.length < 2) return;
  const live = forceLive !== null ? forceLive : $("#liveSearchCheck").checked;
  const promoOnly = $("#promoOnlyCompareCheck").checked;
  const stores = getCompareStores();
  const baseUnit = $("#compareUnitFilter").value;

  $("#compareSummary").textContent = live
    ? `Запрос полных онлайн-каталогов (Сільпо, АТБ, ЕКО-маркет) по «${q}»...`
    : `Поиск и сравнение по «${q}»...`;

  let data;
  if (state.staticMode) {
    data = staticCompare(q, selectedBrand, stores, baseUnit, promoOnly);
  } else {
    const params = new URLSearchParams({
      q,
      live: String(live),
      promo_only: String(promoOnly),
    });
    if (selectedBrand) params.set("brand", selectedBrand);
    if (stores.length > 0) params.set("stores", stores.join(","));
    if (baseUnit) params.set("base_unit", baseUnit);

    const res = await fetch(`/api/compare?${params.toString()}`);
    data = await res.json();
  }
  state.lastCompareData = data;
  state.lastCompareQuery = q;

  const errKeys = Object.keys(data.live_errors || {});
  if (errKeys.length > 0) {
    showToast(`Часть онлайн-запросов не ответила: ${errKeys.join(", ")}`, "warn");
  }

  const brandNote = data.selected_brand ? ` • бренд: ${data.selected_brand}` : "";
  $("#compareSummary").textContent =
    `Найдено: ${data.total_items} товаров • кросс-магазинных совпадений: ${data.groups.length}${brandNote} (запрос: ${data.uk_queries[0] || q})`;

  // 1. Brand facets bar
  const facetsEl = $("#brandFacets");
  if (data.brands && data.brands.length > 0) {
    facetsEl.classList.remove("hidden");
    const allActive = !data.selected_brand ? "active" : "";
    const pills = [
      `<button type="button" class="brand-pill ${allActive}" data-brand="">Все бренды</button>`,
      ...data.brands.slice(0, 18).map((b) => {
        const isAct = data.selected_brand && data.selected_brand.toLowerCase() === b.brand.toLowerCase() ? "active" : "";
        const tag =
          b.stores_count >= 2
            ? `<span class="multi-tag">${b.stores_count} маг.</span>`
            : `<span style="opacity:0.65;font-size:11px">1 маг.</span>`;
        return `<button type="button" class="brand-pill ${isAct}" data-brand="${escapeHtml(b.brand)}">${escapeHtml(b.brand)} ${tag}</button>`;
      }),
    ];
    facetsEl.innerHTML = pills.join("");
    $$(".brand-pill").forEach((pill) => {
      pill.addEventListener("click", () => {
        const b = pill.dataset.brand || null;
        runCompare(q, b, false);
      });
    });
  } else {
    facetsEl.classList.add("hidden");
    facetsEl.innerHTML = "";
  }

  // 2. Store leaders (3-column best price per chain)
  const leaders = data.store_leaders || {};
  const leaderValues = Object.values(leaders);
  const leadersSection = $("#storeLeadersSection");
  if (leaderValues.length > 0) {
    leadersSection.classList.remove("hidden");
    const minLeaderPrice = Math.min(...leaderValues.map((x) => x.unit_price));
    $("#storeLeaders").innerHTML = STORE_ORDER.map((s) => {
      const offer = leaders[s.id] || null;
      const isBest = Boolean(offer && offer.unit_price <= minLeaderPrice + 0.001 && leaderValues.length >= 2);
      return renderStoreSlot(s.id, s.label, offer, isBest, 0);
    }).join("");
  } else {
    leadersSection.classList.add("hidden");
  }

  renderCompareResults();
}

async function loadBudgetCooking() {
  if (state.staticMode) {
    state.budgetData = (state.snapshot && state.snapshot.budget_cooking) || null;
  } else {
    try {
      const res = await fetch("/api/budget-cooking");
      if (res.ok) state.budgetData = await res.json();
    } catch (_) {
      state.budgetData = null;
    }
  }
  renderBudgetCooking();
}

function getBudgetCandidates(stapleId) {
  const best = state.budgetData?.best_offers?.[stapleId];
  if (!best) return [];
  const keys = state.budgetStore === "all" ? ["atb", "silpo", "eko"] : [state.budgetStore];
  const list = [];
  for (const k of keys) {
    const arr = best[k] || [];
    arr.forEach((offer, idx) => {
      list.push({ storeKey: k, idx, offer });
    });
  }
  list.sort((a, b) => (a.offer.net_price_kg - b.offer.net_price_kg) || (a.offer.price - b.offer.price));
  return list.slice(0, 3);
}

function renderBudgetTableRow(staple, mode) {
  const cands = getBudgetCandidates(staple.id);
  const chosenIdx = Math.min(state.budgetTableChoices[staple.id] || 0, Math.max(0, cands.length - 1));
  const picked = cands[chosenIdx]?.offer || null;

  const metaParts = [
    `${staple.kcal_100g} ккал`,
    `Б ${staple.protein_100g}г`,
    staple.yield_factor < 1 ? `вихід ${Math.round(staple.yield_factor * 100)}%` : "нетто 100%",
  ];
  const nameCell = `
    <div class="budget-staple-name">${escapeHtml(staple.name)}</div>
    <div class="budget-staple-meta">${metaParts.join(" • ")}</div>
  `;

  if (!picked) {
    return `
      <tr style="opacity:0.55">
        <td>${nameCell}</td>
        <td colspan="6" style="color:var(--muted)">Немає пропозицій у вибраній мережі</td>
      </tr>
    `;
  }

  const key = cartKey(picked);
  state.itemLookup.set(key, picked);
  const inC = isInCart(picked);
  const titleHtml = picked.product_url
    ? `<a href="${escapeHtml(picked.product_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(picked.title)} ↗</a>`
    : escapeHtml(picked.title);

  const variantSelect =
    cands.length > 1
      ? `<select class="variant-select budget-var-select" data-sid="${escapeHtml(staple.id)}">
          ${cands
            .map(
              (c, i) =>
                `<option value="${i}" ${i === chosenIdx ? "selected" : ""}>#${i + 1} ${escapeHtml(c.offer.store_label)} — ${fmtPrice(c.offer.net_price_kg)}/кг</option>`
            )
            .join("")}
        </select>`
      : `<span style="font-size:11px;color:var(--muted)">1 варіант</span>`;

  const metricVal =
    mode === "protein"
      ? picked.price_per_100g_protein != null
        ? `${fmtPrice(picked.price_per_100g_protein)}`
        : "—"
      : picked.price_per_1000_kcal != null
      ? `${fmtPrice(picked.price_per_1000_kcal)}`
      : "—";

  return `
    <tr>
      <td>${nameCell}</td>
      <td>
        <span class="store-pill ${picked.store}" style="margin-right:6px">${escapeHtml(picked.store_label)}</span>
        ${titleHtml}
        <div class="budget-staple-meta">${escapeHtml(picked.quantity_display)}${picked.discount_pct > 0 ? ` • акція -${picked.discount_pct}%` : ""}</div>
      </td>
      <td>${variantSelect}</td>
      <td><strong>${fmtPrice(picked.price)}</strong></td>
      <td>${fmtPrice(picked.net_price_kg)}</td>
      <td class="budget-metric-strong">${metricVal}</td>
      <td>
        <button type="button" class="add-cart-btn ${inC ? "in-cart" : ""}" data-cart-key="${escapeHtml(key)}">${inC ? "✓ В списке" : "+ В список"}</button>
      </td>
    </tr>
  `;
}

function renderBudgetCooking() {
  const data = state.budgetData;
  const pBody = $("#budgetProteinBody");
  const cBody = $("#budgetCarbBody");
  const rGrid = $("#budgetRecipesGrid");
  if (!pBody || !cBody || !rGrid) return;

  if (!data || !data.catalog) {
    pBody.innerHTML = `<tr><td colspan="7">Дані «Бюджетної кухні» не завантажені.</td></tr>`;
    cBody.innerHTML = "";
    rGrid.innerHTML = "";
    return;
  }

  const catalogById = Object.fromEntries(data.catalog.map((s) => [s.id, s]));

  // 1. Protein table (sorted by price_per_100g_protein)
  const proteins = data.catalog
    .filter((s) => s.role === "protein")
    .map((s) => {
      const cands = getBudgetCandidates(s.id);
      const idx = Math.min(state.budgetTableChoices[s.id] || 0, Math.max(0, cands.length - 1));
      const best = cands[idx]?.offer || null;
      return { staple: s, sortVal: best?.price_per_100g_protein ?? 999999 };
    })
    .sort((a, b) => a.sortVal - b.sortVal);
  pBody.innerHTML = proteins.map((x) => renderBudgetTableRow(x.staple, "protein")).join("");

  // 2. Carbs / Fats / Veg table (sorted by price_per_1000_kcal or net_price_kg)
  const others = data.catalog
    .filter((s) => s.role !== "protein")
    .map((s) => {
      const cands = getBudgetCandidates(s.id);
      const idx = Math.min(state.budgetTableChoices[s.id] || 0, Math.max(0, cands.length - 1));
      const best = cands[idx]?.offer || null;
      const sortVal =
        state.budgetCarbSort === "kg"
          ? best?.net_price_kg ?? 999999
          : best?.price_per_1000_kcal ?? 999999;
      return { staple: s, sortVal };
    })
    .sort((a, b) => a.sortVal - b.sortVal);
  cBody.innerHTML = others.map((x) => renderBudgetTableRow(x.staple, "kcal")).join("");

  $$(".budget-var-select").forEach((sel) => {
    sel.addEventListener("change", () => {
      state.budgetTableChoices[sel.dataset.sid] = Number(sel.value);
      renderBudgetCooking();
    });
  });

  // 3. Recipes evaluated dynamically for the selected store(s)
  const evaluated = (data.recipes || []).map((recipe) => {
    let totalKcal = 0;
    let totalP = 0;
    let totalF = 0;
    let totalC = 0;
    let dailyCost = 0;
    let missingSlots = 0;
    const uniquePacks = new Map();
    const resolvedSlots = [];

    recipe.slots.forEach((slot, sIdx) => {
      // Collect all candidate offers across all interchangeable staple_ids of this slot
      const options = [];
      for (const sid of slot.staple_ids) {
        const st = catalogById[sid];
        if (!st) continue;
        const cands = getBudgetCandidates(sid);
        cands.forEach((c, cIdx) => {
          const slotCost = (c.offer.net_price_kg * slot.net_grams) / 1000.0;
          options.push({
            optKey: `${sid}|${c.storeKey}|${cIdx}`,
            staple: st,
            offer: c.offer,
            slotCost,
          });
        });
      }
      options.sort((a, b) => a.slotCost - b.slotCost);

      const overrideKey = `${recipe.id}:${sIdx}`;
      const chosenOptKey = state.recipeSlotOverrides[overrideKey];
      const chosen =
        options.find((o) => o.optKey === chosenOptKey) || options[0] || null;

      if (chosen) {
        const st = chosen.staple;
        const mult = slot.net_grams / 100.0;
        totalKcal += st.kcal_100g * mult;
        totalP += st.protein_100g * mult;
        totalF += st.fat_100g * mult;
        totalC += st.carb_100g * mult;
        dailyCost += chosen.slotCost;
        const buyGrams = Math.round(slot.net_grams / (st.yield_factor || 1.0));
        const pKey = cartKey(chosen.offer);
        state.itemLookup.set(pKey, chosen.offer);
        if (!uniquePacks.has(pKey)) uniquePacks.set(pKey, chosen.offer);
        resolvedSlots.push({ slot, sIdx, chosen, options, buyGrams });
      } else {
        missingSlots += 1;
        const fallbackSt = catalogById[slot.staple_ids[0]];
        if (fallbackSt) {
          const mult = slot.net_grams / 100.0;
          totalKcal += fallbackSt.kcal_100g * mult;
          totalP += fallbackSt.protein_100g * mult;
          totalF += fallbackSt.fat_100g * mult;
          totalC += fallbackSt.carb_100g * mult;
        }
        resolvedSlots.push({ slot, sIdx, chosen: null, options: [], buyGrams: slot.net_grams });
      }
    });

    const packCheck = [...uniquePacks.values()].reduce((acc, o) => acc + o.price, 0);
    return {
      recipe,
      totalKcal: Math.round(totalKcal),
      totalP: Math.round(totalP),
      totalF: Math.round(totalF),
      totalC: Math.round(totalC),
      dailyCost: Number(dailyCost.toFixed(2)),
      packCheck: Number(packCheck.toFixed(2)),
      missingSlots,
      packKeys: [...uniquePacks.keys()],
      resolvedSlots,
    };
  });

  evaluated.sort((a, b) => (a.missingSlots - b.missingSlots) || (a.dailyCost - b.dailyCost));

  rGrid.innerHTML = evaluated
    .map((ev) => {
      const r = ev.recipe;
      const slotsHtml = ev.resolvedSlots
        .map((rs) => {
          if (!rs.chosen) {
            return `
              <div class="recipe-slot-row" style="opacity:0.65">
                <div class="recipe-slot-top">
                  <strong>${escapeHtml(rs.slot.label)}</strong>
                  <span class="recipe-slot-weights">${rs.slot.net_grams} г нетто</span>
                </div>
                <div style="color:var(--warn)">Немає пропозицій у вибраній мережі</div>
              </div>
            `;
          }
          const off = rs.chosen.offer;
          const linkHtml = off.product_url
            ? `<a class="table-link-btn" href="${escapeHtml(off.product_url)}" target="_blank" rel="noopener noreferrer">↗</a>`
            : "";
          const selectHtml = `<select class="recipe-slot-select" data-rkey="${escapeHtml(`${r.id}:${rs.sIdx}`)}">
            ${rs.options
              .map(
                (o) =>
                  `<option value="${escapeHtml(o.optKey)}" ${o.optKey === rs.chosen.optKey ? "selected" : ""}>[${escapeHtml(o.offer.store_label)}] ${escapeHtml(o.offer.title.slice(0, 48))} — ${fmtPrice(o.slotCost)}/день (${fmtPrice(o.offer.price)} пачка)</option>`
              )
              .join("")}
          </select>`;

          return `
            <div class="recipe-slot-row">
              <div class="recipe-slot-top">
                <strong>${escapeHtml(rs.slot.label)}</strong>
                <span class="recipe-slot-weights">${rs.slot.net_grams} г нетто → купити <strong>${rs.buyGrams} г</strong> • <strong style="color:#34d399">${fmtPrice(rs.chosen.slotCost)}</strong></span>
              </div>
              <div class="recipe-slot-controls">
                ${selectHtml}
                ${linkHtml}
              </div>
            </div>
          `;
        })
        .join("");

      const stepsHtml = (r.steps || []).length
        ? `<details class="recipe-steps"><summary>Як готувати (~${r.cook_time_min || 25} хв)</summary><ol>${r.steps.map((st) => `<li>${escapeHtml(st)}</li>`).join("")}</ol></details>`
        : "";

      const missingWarn =
        ev.missingSlots > 0
          ? `<div style="font-size:11px;color:var(--warn)">⚠ ${ev.missingSlots} інгред. відсутні в цій мережі — собівартість часткова</div>`
          : "";

      return `
        <article class="recipe-card">
          <div class="recipe-head">
            <h4>${escapeHtml(r.name)}</h4>
            <span class="recipe-appliance">${escapeHtml(r.appliance)}</span>
          </div>
          <p class="recipe-desc">${escapeHtml(r.description)}</p>
          <div class="recipe-macros">
            <span class="macro-pill"><strong>${ev.totalKcal}</strong> ккал</span>
            <span class="macro-pill">Білок: <strong>${ev.totalP} г</strong></span>
            <span class="macro-pill">Жири: <strong>${ev.totalF} г</strong></span>
            <span class="macro-pill">Вугл: <strong>${ev.totalC} г</strong></span>
            <span class="macro-pill">${escapeHtml(r.meals_format)}</span>
          </div>
          <div class="recipe-cost-box">
            <div>
              <div style="font-size:11px;color:var(--muted)">Собівартість 1 дня</div>
              <div class="recipe-daily-cost">${fmtPrice(ev.dailyCost)}</div>
            </div>
            <div class="recipe-pack-check">
              Чек закупівлі пачками: <strong style="color:var(--text)">${fmtPrice(ev.packCheck)}</strong>
            </div>
          </div>
          ${missingWarn}
          <div class="recipe-slots">${slotsHtml}</div>
          ${stepsHtml}
          <div class="recipe-footer">
            <button type="button" class="btn btn-primary btn-sm add-recipe-cart-btn" data-pack-keys="${escapeHtml(ev.packKeys.join(","))}">🛒 У список покупок (${ev.packKeys.length} поз.)</button>
          </div>
        </article>
      `;
    })
    .join("");

  $$(".recipe-slot-select").forEach((sel) => {
    sel.addEventListener("change", () => {
      state.recipeSlotOverrides[sel.dataset.rkey] = sel.value;
      renderBudgetCooking();
    });
  });

  $$(".add-recipe-cart-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const keys = (btn.dataset.packKeys || "").split(",").filter(Boolean);
      let added = 0;
      for (const k of keys) {
        if (!state.cart.some((x) => x.key === k)) {
          const prod = state.itemLookup.get(k);
          if (prod) {
            state.cart.push({
              key: k,
              store: prod.store,
              store_label: prod.store_label,
              title: prod.title,
              price: prod.price,
              old_price: prod.old_price || null,
              discount_pct: prod.discount_pct || 0,
              savings_uah: prod.savings_uah || 0,
              quantity_display: prod.quantity_display,
              unit_price: prod.unit_price,
              base_unit: prod.base_unit,
              product_url: prod.product_url || "",
              qty: 1,
              bought: false,
            });
            added += 1;
          }
        }
      }
      saveCart();
      renderCart();
      renderBudgetCooking();
      showToast(
        added > 0
          ? `Додано ${added} товарів рецепта у список покупок`
          : "Усі товари цього рецепта вже у списку покупок"
      );
    });
  });
}

// ---------- GLOVO FOOD DELIVERY TAB ----------
const GLOVO_DISH_SORTS = [
  ["discount_desc", "Скидка %: макс → мин"],
  ["price_asc", "Цена: дешевле → дороже"],
  ["price_desc", "Цена: дороже → дешевле"],
  ["savings_desc", "Макс. экономия (₴)"],
  ["store_asc", "По заведению (А → Я)"],
  ["name_asc", "По названию (А → Я)"],
];

const GLOVO_STORE_SORTS = [
  ["promo_first", "Сначала со скидками"],
  ["rating_desc", "По рейтингу: макс → мин"],
  ["free_delivery_first", "Сначала бесплатная доставка"],
  ["name_asc", "По названию (А → Я)"],
];

function renderGlovoSortOptions() {
  const sel = $("#glovoSortSelect");
  if (!sel) return;
  const opts = state.glovoView === "restaurants" ? GLOVO_STORE_SORTS : GLOVO_DISH_SORTS;
  const prev = sel.value;
  sel.innerHTML = opts.map(([v, label]) => `<option value="${v}">${label}</option>`).join("");
  if (opts.some(([v]) => v === prev)) sel.value = prev;
}

function getGlovoDishCounts() {
  const counts = new Map();
  for (const it of (state.glovoData && state.glovoData.items) || []) {
    if (!it.store_slug) continue;
    counts.set(it.store_slug, (counts.get(it.store_slug) || 0) + 1);
  }
  return counts;
}

function getRestaurantMaxDiscount(r) {
  let maxPct = 0;
  for (const p of r.promotions || []) {
    const m = String(p.benefit || "").match(/(\d+)\s*%/);
    if (m) maxPct = Math.max(maxPct, parseInt(m[1], 10));
  }
  return maxPct;
}

function glovoMatchesCuisine(obj, selectedCuisine) {
  if (!selectedCuisine) return true;
  if (!obj) return false;
  if (obj.cuisine === selectedCuisine) return true;
  return Array.isArray(obj.cuisines) && obj.cuisines.includes(selectedCuisine);
}

function populateGlovoSelects() {
  const restaurants = (state.glovoData && state.glovoData.restaurants) || [];
  const dishCounts = getGlovoDishCounts();
  const cuisineSel = $("#glovoCuisineSelect");
  const storeSel = $("#glovoStoreSelect");
  if (cuisineSel) {
    const prev = cuisineSel.value;
    const cuisineSet = new Set();
    for (const r of restaurants) {
      if (r.cuisine) cuisineSet.add(r.cuisine);
      if (Array.isArray(r.cuisines)) {
        for (const c of r.cuisines) if (c) cuisineSet.add(c);
      }
    }
    const cuisines = [...cuisineSet].sort((a, b) => a.localeCompare(b, "uk"));
    cuisineSel.innerHTML =
      `<option value="">Все кухни (${cuisines.length})</option>` +
      cuisines.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    if (cuisines.includes(prev)) cuisineSel.value = prev;
  }
  if (storeSel) {
    const prev = storeSel.value;
    const withDishes = restaurants
      .filter((r) => (dishCounts.get(r.slug) || 0) > 0)
      .sort(
        (a, b) =>
          (dishCounts.get(b.slug) || 0) - (dishCounts.get(a.slug) || 0) ||
          (a.name || "").localeCompare(b.name || "", "uk")
      );
    storeSel.innerHTML =
      `<option value="">Все заведения с меню (${withDishes.length})</option>` +
      withDishes
        .map(
          (r) =>
            `<option value="${escapeHtml(r.slug)}">${escapeHtml(r.name)} (${dishCounts.get(r.slug)})</option>`
        )
        .join("");
    if (withDishes.some((r) => r.slug === prev)) storeSel.value = prev;
  }
}

function updateGlovoMeta() {
  const metaEl = $("#glovoMeta");
  if (!metaEl) return;
  const d = state.glovoData;
  if (!d) {
    metaEl.textContent = "Нет данных Glovo";
    return;
  }
  const dt = d.scraped_at ? new Date(d.scraped_at).toLocaleString("ru-RU") : "—";
  metaEl.textContent =
    `Обновлено: ${dt} • Заведений: ${d.total_restaurants || 0} (с акциями: ${d.promo_restaurants || 0}) • ` +
    `Меню загружено: ${d.menus_fetched || 0} • Блюд по акции: ${d.promo_items || 0}`;
}

async function loadGlovoData(force = false) {
  if (state.glovoLoading) return;
  if (state.glovoLoaded && !force) {
    renderGlovo();
    return;
  }
  const syncBtn = $("#glovoSyncBtn");
  if (state.staticMode && syncBtn) syncBtn.classList.add("hidden");

  state.glovoLoading = true;
  try {
    const url = state.staticMode ? `./data/glovo.json?t=${Date.now()}` : "/api/glovo";
    const res = await fetch(url, { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.glovoData = await res.json();
    state.glovoLoaded = true;
    renderGlovoSortOptions();
    populateGlovoSelects();
    updateGlovoMeta();
    renderGlovo();
  } catch (err) {
    $("#glovoMeta").textContent = "Данные Glovo ещё не загружены.";
    $("#glovoCount").textContent = `Ошибка загрузки: ${err.message || err}`;
    $("#glovoGrid").innerHTML = "";
  } finally {
    state.glovoLoading = false;
  }
}

async function syncGlovoNow() {
  const btn = $("#glovoSyncBtn");
  if (!btn || state.staticMode) return;
  btn.disabled = true;
  const orig = btn.textContent;
  btn.textContent = "⏳ Загрузка Glovo...";
  try {
    const res = await fetch("/api/glovo/sync?max_stores=25&subtypes=true", { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.glovoData = await res.json();
    state.glovoLoaded = true;
    state.glovoShown = state.glovoLimit;
    populateGlovoSelects();
    updateGlovoMeta();
    renderGlovo();
    showToast(
      `Glovo обновлён: ${state.glovoData.total_restaurants} заведений, ${state.glovoData.promo_items} акций`
    );
  } catch (err) {
    showToast(`Ошибка обновления Glovo: ${err.message || err}`, "warn");
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

function getGlovoStoreMap() {
  const map = new Map();
  for (const r of (state.glovoData && state.glovoData.restaurants) || []) {
    map.set(r.slug, r);
  }
  return map;
}

function getFilteredGlovoDishes() {
  const items = (state.glovoData && state.glovoData.items) || [];
  const storeMap = getGlovoStoreMap();
  const q = ($("#glovoSearch")?.value || "").trim().toLowerCase();
  const cuisine = $("#glovoCuisineSelect")?.value || "";
  const storeSlug = $("#glovoStoreSelect")?.value || "";
  const maxPriceRaw = ($("#glovoMaxPrice")?.value || "").trim();
  const maxPrice = maxPriceRaw && Number(maxPriceRaw) > 0 ? Number(maxPriceRaw) : 0;
  const minDisc = Number($("#glovoMinDiscount")?.value || 0);
  const sort = $("#glovoSortSelect")?.value || "discount_desc";

  const filtered = items.filter((it) => {
    const st = storeMap.get(it.store_slug);
    if (cuisine && !glovoMatchesCuisine(it, cuisine) && !glovoMatchesCuisine(st, cuisine)) return false;
    if (storeSlug && it.store_slug !== storeSlug) return false;
    if (maxPrice > 0 && Number(it.price || 0) > maxPrice) return false;
    if (state.glovoFreeDelivery && !(st && st.free_delivery)) return false;
    const regPct = Number(it.discount_pct || 0);
    const anyPct = regPct || Number(it.prime_discount_pct || 0);
    if (state.glovoNoPrimeOnly && !(regPct > 0 || (it.old_price && it.old_price > it.price))) {
      return false;
    }
    const effPct = state.glovoNoPrimeOnly ? regPct : anyPct;
    if (minDisc > 0 && effPct < minDisc) return false;
    if (state.glovoHotOnly && effPct < 30) return false;
    if (q) {
      const hay = `${it.name || ""} ${it.description || ""} ${it.store_name || ""} ${
        it.cuisine || ""
      }`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  filtered.sort((a, b) => {
    const da = Number(a.discount_pct || a.prime_discount_pct || 0);
    const db = Number(b.discount_pct || b.prime_discount_pct || 0);
    if (sort === "price_asc") return (a.price || 0) - (b.price || 0) || db - da;
    if (sort === "price_desc") return (b.price || 0) - (a.price || 0) || db - da;
    if (sort === "savings_desc") {
      const sa = a.old_price ? a.old_price - a.price : 0;
      const sb = b.old_price ? b.old_price - b.price : 0;
      return sb - sa || db - da;
    }
    if (sort === "store_asc") {
      return (a.store_name || "").localeCompare(b.store_name || "", "uk") || db - da;
    }
    if (sort === "name_asc") return (a.name || "").localeCompare(b.name || "", "uk");
    return db - da || (a.price || 0) - (b.price || 0);
  });

  return { filtered, storeMap };
}

function getFilteredGlovoRestaurants() {
  const restaurants = (state.glovoData && state.glovoData.restaurants) || [];
  const q = ($("#glovoSearch")?.value || "").trim().toLowerCase();
  const cuisine = $("#glovoCuisineSelect")?.value || "";
  const sort = $("#glovoSortSelect")?.value || "promo_first";

  const filtered = restaurants.filter((r) => {
    if (cuisine && !glovoMatchesCuisine(r, cuisine)) return false;
    if (state.glovoFreeDelivery && !r.free_delivery) return false;
    if (state.glovoHotOnly && getRestaurantMaxDiscount(r) < 30) return false;
    if (q) {
      const promoText = (r.promotions || []).map((p) => `${p.benefit || ""} ${p.description || ""}`).join(" ");
      const hay = `${r.name || ""} ${r.cuisine || ""} ${promoText}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const parseRating = (val) => parseInt(String(val || "0").replace(/\D/g, ""), 10) || 0;
  filtered.sort((a, b) => {
    if (sort === "rating_desc") return parseRating(b.rating) - parseRating(a.rating);
    if (sort === "free_delivery_first") {
      return Number(!!b.free_delivery) - Number(!!a.free_delivery) || Number(!!b.has_promo) - Number(!!a.has_promo);
    }
    if (sort === "name_asc") return (a.name || "").localeCompare(b.name || "", "uk");
    return (
      Number(!!b.has_promo) - Number(!!a.has_promo) ||
      Number(!!b.free_delivery) - Number(!!a.free_delivery) ||
      parseRating(b.rating) - parseRating(a.rating)
    );
  });

  return filtered;
}

function renderGlovoDishCard(it, storeMap) {
  const st = storeMap.get(it.store_slug);
  const disc = it.discount_pct ? `-${it.discount_pct}%` : it.promo_label || "";
  const badgeHtml = disc
    ? `<span class="discount-badge">${escapeHtml(disc)}</span>`
    : it.prime_discount_pct
      ? `<span class="discount-badge glovo-prime-badge">Prime -${it.prime_discount_pct}%</span>`
      : "";
  const oldHtml = it.old_price ? `<span class="price-old">${fmtPrice(it.old_price)}</span>` : "";
  const primeHtml =
    it.prime_price !== undefined && it.prime_price !== null
      ? `<span class="glovo-prime-pill">Prime: ${fmtPrice(it.prime_price)}${
          it.prime_discount_pct ? ` (-${it.prime_discount_pct}%)` : ""
        }</span>`
      : "";
  const storeMetaParts = [];
  if (st?.rating) storeMetaParts.push(`⭐ ${escapeHtml(st.rating)}`);
  if (st?.eta) storeMetaParts.push(`🕒 ${escapeHtml(st.eta)}`);
  if (st?.delivery_fee) storeMetaParts.push(`🛵 ${escapeHtml(st.delivery_fee)}`);

  const imgInner = it.image_url
    ? `<img src="${escapeHtml(it.image_url)}" alt="${escapeHtml(it.name)}" loading="lazy" />`
    : `<div class="glovo-no-img">🍽️ ${escapeHtml(it.cuisine || "Glovo")}</div>`;
  const imgHtml = it.store_url
    ? `<a class="card-media-link" href="${escapeHtml(it.store_url)}" target="_blank" rel="noopener noreferrer">${imgInner}</a>`
    : imgInner;

  return `
    <article class="product-card">
      <div class="card-media glovo-media">
        <span class="store-pill glovo">${escapeHtml(it.store_name || it.store_slug || "Glovo")}</span>
        ${badgeHtml}
        ${imgHtml}
      </div>
      <div class="card-body">
        <div class="card-cat">
          <span>${escapeHtml(it.cuisine || "Їжа")}</span>
          <span>${st?.free_delivery ? "🆓 Безкоштовна" : ""}</span>
        </div>
        ${
          it.store_url
            ? `<a class="card-title" href="${escapeHtml(it.store_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(it.name)}</a>`
            : `<span class="card-title">${escapeHtml(it.name)}</span>`
        }
        ${it.description ? `<p class="glovo-desc">${escapeHtml(it.description)}</p>` : ""}
        <div class="card-prices">
          <span class="price-now">${fmtPrice(it.price)}</span>
          ${oldHtml}
        </div>
        ${primeHtml ? `<div>${primeHtml}</div>` : ""}
        ${storeMetaParts.length ? `<div class="glovo-store-card-meta">${storeMetaParts.join(" • ")}</div>` : ""}
        <div class="card-actions-row">
          ${
            it.store_url
              ? `<a class="product-link-btn" href="${escapeHtml(it.store_url)}" target="_blank" rel="noopener noreferrer">В Glovo ↗</a>`
              : ""
          }
        </div>
      </div>
    </article>
  `;
}

function renderGlovoRestaurantCard(r, dishCounts) {
  const dishCount = (dishCounts && dishCounts.get(r.slug)) || 0;
  const promosHtml = (r.promotions || [])
    .map(
      (p) =>
        `<span class="glovo-promo-tag ${p.is_prime ? "prime" : ""}">${escapeHtml(p.benefit || p.type || "Акція")}${
          p.description ? ` ${escapeHtml(p.description)}` : ""
        }</span>`
    )
    .join("");
  return `
    <article class="product-card">
      <div class="card-body">
        <div class="glovo-card-head">
          <span class="store-pill glovo static-pill">Glovo</span>
          ${r.rating ? `<span class="glovo-rating-pill">⭐ ${escapeHtml(r.rating)}</span>` : ""}
        </div>
        <div class="card-cat">
          <span>${escapeHtml(r.cuisine || "Заклад")}</span>
          <span>${escapeHtml(r.votes || "")}</span>
        </div>
        <a class="card-title" href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(r.name)}</a>
        <div class="glovo-store-card-meta">
          ${r.eta ? `<span>🕒 ${escapeHtml(r.eta)}</span>` : ""}
          ${r.delivery_fee ? `<span>🛵 ${escapeHtml(r.delivery_fee)}</span>` : ""}
          ${r.in_store_prices ? `<span>🏪 Ціни як у закладі</span>` : ""}
        </div>
        ${promosHtml ? `<div class="glovo-promo-tags">${promosHtml}</div>` : ""}
        <div class="card-actions-row">
          <a class="product-link-btn" href="${escapeHtml(r.url)}" target="_blank" rel="noopener noreferrer">В Glovo ↗</a>
          ${
            dishCount > 0
              ? `<button type="button" class="add-cart-btn glovo-open-menu-btn" data-slug="${escapeHtml(r.slug)}">Скидки меню (${dishCount})</button>`
              : ""
          }
        </div>
      </div>
    </article>
  `;
}

function renderGlovo() {
  const grid = $("#glovoGrid");
  const countEl = $("#glovoCount");
  const moreBtn = $("#glovoLoadMoreBtn");
  const exportBtn = $("#glovoExportJsonBtn");
  const noPrimeBtn = $("#glovoNoPrimeOnlyChip");
  const minDiscSel = $("#glovoMinDiscount");
  const maxPriceEl = $("#glovoMaxPrice");
  const storeSel = $("#glovoStoreSelect");
  if (!grid || !countEl) return;

  const isDishes = state.glovoView === "dishes";
  if (noPrimeBtn) noPrimeBtn.classList.toggle("hidden", !isDishes);
  if (minDiscSel) minDiscSel.classList.toggle("hidden", !isDishes);
  if (maxPriceEl) maxPriceEl.classList.toggle("hidden", !isDishes);
  if (storeSel) storeSel.classList.toggle("hidden", !isDishes);

  if (!state.glovoData) {
    countEl.textContent = "Нет данных Glovo";
    grid.innerHTML = "";
    moreBtn?.classList.add("hidden");
    return;
  }

  if (isDishes) {
    const { filtered, storeMap } = getFilteredGlovoDishes();
    const slice = filtered.slice(0, state.glovoShown);
    countEl.textContent =
      filtered.length > 0
        ? `Найдено блюд: ${filtered.length} (показано ${slice.length})`
        : "Блюда не найдены. Ослабьте фильтры.";
    if (exportBtn) {
      exportBtn.disabled = filtered.length === 0;
      exportBtn.textContent = filtered.length > 0 ? `📥 Скачать JSON (${filtered.length})` : "📥 Скачать JSON";
    }
    grid.innerHTML = slice.map((it) => renderGlovoDishCard(it, storeMap)).join("");
    if (moreBtn) moreBtn.classList.toggle("hidden", slice.length >= filtered.length);
  } else {
    const filtered = getFilteredGlovoRestaurants();
    const dishCounts = getGlovoDishCounts();
    const slice = filtered.slice(0, state.glovoShown);
    countEl.textContent =
      filtered.length > 0
        ? `Найдено заведений: ${filtered.length} (показано ${slice.length})`
        : "Заведения не найдены. Ослабьте фильтры.";
    if (exportBtn) {
      exportBtn.disabled = filtered.length === 0;
      exportBtn.textContent = filtered.length > 0 ? `📥 Скачать JSON (${filtered.length})` : "📥 Скачать JSON";
    }
    grid.innerHTML = slice.map((r) => renderGlovoRestaurantCard(r, dishCounts)).join("");
    if (moreBtn) moreBtn.classList.toggle("hidden", slice.length >= filtered.length);
  }
}

function exportGlovoJson() {
  if (!state.glovoData) return;
  const today = new Date().toISOString().slice(0, 10);
  const isDishes = state.glovoView === "dishes";
  const rows = isDishes ? getFilteredGlovoDishes().filtered : getFilteredGlovoRestaurants();
  const payload = {
    exported_at: new Date().toISOString(),
    source: "glovo",
    view: state.glovoView,
    total: rows.length,
    items: rows,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  triggerJsonDownload(blob, `glovo_${state.glovoView}_${today}.json`);
  showToast(`Скачано ${rows.length} записей Glovo в JSON`);
}

// ---------- PUZATA HATA (CHOICEQR) TAB ----------
function updatePuzataMeta() {
  const titleEl = $("#puzataTitle");
  const metaEl = $("#puzataMeta");
  const d = state.puzataData;
  if (!d) {
    if (metaEl) metaEl.textContent = "Нет данных Пузата Хата";
    return;
  }
  if (titleEl) titleEl.textContent = `🥟 ${d.place_name || "Пузата Хата"}`;
  if (metaEl) {
    const dt = d.scraped_at ? new Date(d.scraped_at).toLocaleString("ru-RU") : "—";
    const cats = (d.categories || []).length;
    metaEl.textContent = `Обновлено: ${dt} • Категорий: ${cats} • Блюд: ${d.total_items || 0}`;
  }
}

function renderPuzataCategoryControls() {
  const cats = (state.puzataData && state.puzataData.categories) || [];
  const sel = $("#puzataCategorySelect");
  const pills = $("#puzataCatPills");
  const total = (state.puzataData && state.puzataData.total_items) || 0;

  if (sel) {
    sel.innerHTML =
      `<option value="">Все категории (${total})</option>` +
      cats
        .map(
          (c) =>
            `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count})</option>`
        )
        .join("");
    sel.value = state.puzataCategory;
  }
  if (pills) {
    const allChip = `<button type="button" class="quick-filter-chip ${
      !state.puzataCategory ? "active" : ""
    }" data-pcat="">Усі (${total})</button>`;
    const catChips = cats
      .map(
        (c) =>
          `<button type="button" class="quick-filter-chip ${
            state.puzataCategory === c.name ? "active" : ""
          }" data-pcat="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count})</button>`
      )
      .join("");
    pills.innerHTML = allChip + catChips;
  }
}

async function loadPuzataData(force = false) {
  if (state.puzataLoading) return;
  if (state.puzataLoaded && !force) {
    renderPuzata();
    return;
  }
  const syncBtn = $("#puzataSyncBtn");
  if (state.staticMode && syncBtn) syncBtn.classList.add("hidden");

  state.puzataLoading = true;
  try {
    const url = state.staticMode ? `./data/puzata_hata.json?t=${Date.now()}` : "/api/puzata-hata";
    const res = await fetch(url, { cache: "no-cache" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.puzataData = await res.json();
    state.puzataLoaded = true;
    updatePuzataMeta();
    renderPuzataCategoryControls();
    renderPuzata();
  } catch (err) {
    if ($("#puzataMeta")) $("#puzataMeta").textContent = "Данные Пузата Хата ещё не загружены.";
    if ($("#puzataCount")) $("#puzataCount").textContent = `Ошибка загрузки: ${err.message || err}`;
    if ($("#puzataGrid")) $("#puzataGrid").innerHTML = "";
  } finally {
    state.puzataLoading = false;
  }
}

async function syncPuzataNow() {
  const btn = $("#puzataSyncBtn");
  if (!btn || state.staticMode) return;
  btn.disabled = true;
  const orig = btn.textContent;
  btn.textContent = "⏳ Обновление...";
  try {
    const res = await fetch("/api/puzata-hata/sync", { method: "POST" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.puzataData = await res.json();
    state.puzataLoaded = true;
    state.puzataShown = state.puzataLimit;
    updatePuzataMeta();
    renderPuzataCategoryControls();
    renderPuzata();
    showToast(`Пузата Хата обновлена: ${state.puzataData.total_items} блюд`);
  } catch (err) {
    showToast(`Ошибка обновления: ${err.message || err}`, "warn");
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

function getFilteredPuzataItems() {
  const items = (state.puzataData && state.puzataData.items) || [];
  const q = ($("#puzataSearch")?.value || "").trim().toLowerCase();
  const cat = state.puzataCategory || "";
  const maxPriceRaw = ($("#puzataMaxPrice")?.value || "").trim();
  const maxPrice = maxPriceRaw && Number(maxPriceRaw) > 0 ? Number(maxPriceRaw) : 0;
  const sort = $("#puzataSortSelect")?.value || "category_order";

  const filtered = items.filter((it) => {
    if (cat && it.category !== cat) return false;
    if (maxPrice > 0 && Number(it.price || 0) > maxPrice) return false;
    if (state.puzataLowKcal && !(it.kcal_100g && Number(it.kcal_100g) <= 200)) return false;
    if (q) {
      const hay = `${it.name || ""} ${it.description || ""} ${it.category || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  if (sort === "price_asc") {
    filtered.sort((a, b) => (a.price || 0) - (b.price || 0));
  } else if (sort === "price_desc") {
    filtered.sort((a, b) => (b.price || 0) - (a.price || 0));
  } else if (sort === "unit_asc") {
    filtered.sort((a, b) => (a.price_per_100 || 999999) - (b.price_per_100 || 999999));
  } else if (sort === "kcal_asc") {
    filtered.sort((a, b) => (a.kcal_100g || 999999) - (b.kcal_100g || 999999));
  } else if (sort === "name_asc") {
    filtered.sort((a, b) => (a.name || "").localeCompare(b.name || "", "uk"));
  }

  return filtered;
}

function renderPuzataCard(it) {
  const imgInner = it.image_url
    ? `<img src="${escapeHtml(it.image_url)}" alt="${escapeHtml(it.name)}" loading="lazy" />`
    : `<div class="glovo-no-img">🥟 ${escapeHtml(it.category || "Страва")}</div>`;
  const imgHtml = it.url
    ? `<a class="card-media-link" href="${escapeHtml(it.url)}" target="_blank" rel="noopener noreferrer">${imgInner}</a>`
    : imgInner;
  const kcalBadge = it.kcal_100g
    ? `<span class="discount-badge puzata-kcal-badge">${it.kcal_100g} ккал</span>`
    : "";
  const unitHtml =
    it.price_per_100 && it.unit_100_label
      ? `<div class="unit-box">
          <span>${escapeHtml(it.weight_display || "")}</span>
          <strong>${fmtPrice(it.price_per_100)} / ${escapeHtml(it.unit_100_label)}</strong>
        </div>`
      : it.weight_display
        ? `<div class="unit-box"><span>${escapeHtml(it.weight_display)}</span><strong>—</strong></div>`
        : "";

  return `
    <article class="product-card">
      <div class="card-media glovo-media">
        <span class="store-pill puzata">${escapeHtml(it.category || "Меню")}</span>
        ${kcalBadge}
        ${imgHtml}
      </div>
      <div class="card-body">
        <div class="card-cat">
          <span>${escapeHtml(it.category || "Пузата Хата")}</span>
          <span>${it.kcal_100g ? `${it.kcal_100g} ккал / 100 г` : ""}</span>
        </div>
        ${
          it.url
            ? `<a class="card-title" href="${escapeHtml(it.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(it.name)}</a>`
            : `<span class="card-title">${escapeHtml(it.name)}</span>`
        }
        ${it.description ? `<p class="glovo-desc">${escapeHtml(it.description)}</p>` : ""}
        <div class="card-prices">
          <span class="price-now">${fmtPrice(it.price)}</span>
        </div>
        ${unitHtml}
        <div class="card-actions-row">
          ${
            it.url
              ? `<a class="product-link-btn" href="${escapeHtml(it.url)}" target="_blank" rel="noopener noreferrer">Открыть меню ↗</a>`
              : ""
          }
        </div>
      </div>
    </article>
  `;
}

function renderPuzata() {
  const grid = $("#puzataGrid");
  const countEl = $("#puzataCount");
  const moreBtn = $("#puzataLoadMoreBtn");
  const exportBtn = $("#puzataExportJsonBtn");
  if (!grid || !countEl) return;

  if (!state.puzataData) {
    countEl.textContent = "Нет данных Пузата Хата";
    grid.innerHTML = "";
    moreBtn?.classList.add("hidden");
    return;
  }

  const filtered = getFilteredPuzataItems();
  const slice = filtered.slice(0, state.puzataShown);
  countEl.textContent =
    filtered.length > 0
      ? `Найдено блюд: ${filtered.length} (показано ${slice.length})`
      : "Блюда не найдены. Ослабьте фильтры.";
  if (exportBtn) {
    exportBtn.disabled = filtered.length === 0;
    exportBtn.textContent = filtered.length > 0 ? `📥 Скачать JSON (${filtered.length})` : "📥 Скачать JSON";
  }
  grid.innerHTML = slice.map(renderPuzataCard).join("");
  if (moreBtn) moreBtn.classList.toggle("hidden", slice.length >= filtered.length);
}

function exportPuzataJson() {
  if (!state.puzataData) return;
  const today = new Date().toISOString().slice(0, 10);
  const rows = getFilteredPuzataItems();
  const payload = {
    exported_at: new Date().toISOString(),
    source: "puzata_hata",
    place_name: state.puzataData.place_name || "Пузата Хата",
    total: rows.length,
    items: rows,
  };
  const blob = new Blob([JSON.stringify(payload, null, 2)], {
    type: "application/json;charset=utf-8",
  });
  triggerJsonDownload(blob, `puzata_hata_${today}.json`);
  showToast(`Скачано ${rows.length} блюд Пузата Хата в JSON`);
}

function bindEvents() {
  // Tabs
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".tab").forEach((t) => t.classList.remove("active"));
      $$(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`#tab-${tab.dataset.tab}`).classList.add("active");
      if (tab.dataset.tab === "glovo") loadGlovoData(false);
      if (tab.dataset.tab === "puzata") loadPuzataData(false);
    });
  });

  // Puzata Hata tab controls
  $("#puzataCatPills")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".quick-filter-chip");
    if (!btn) return;
    state.puzataCategory = btn.dataset.pcat || "";
    if ($("#puzataCategorySelect")) $("#puzataCategorySelect").value = state.puzataCategory;
    state.puzataShown = state.puzataLimit;
    renderPuzataCategoryControls();
    renderPuzata();
  });
  $("#puzataCategorySelect")?.addEventListener("change", () => {
    state.puzataCategory = $("#puzataCategorySelect").value || "";
    state.puzataShown = state.puzataLimit;
    renderPuzataCategoryControls();
    renderPuzata();
  });
  $("#puzataLowKcalChip")?.addEventListener("click", () => {
    state.puzataLowKcal = !state.puzataLowKcal;
    $("#puzataLowKcalChip").classList.toggle("active", state.puzataLowKcal);
    state.puzataShown = state.puzataLimit;
    renderPuzata();
  });
  $("#puzataSearch")?.addEventListener("input", () => {
    clearTimeout(state.puzataSearchTimer);
    state.puzataSearchTimer = setTimeout(() => {
      state.puzataShown = state.puzataLimit;
      renderPuzata();
    }, 200);
  });
  $("#puzataMaxPrice")?.addEventListener("input", () => {
    clearTimeout(state.puzataSearchTimer);
    state.puzataSearchTimer = setTimeout(() => {
      state.puzataShown = state.puzataLimit;
      renderPuzata();
    }, 250);
  });
  $("#puzataSortSelect")?.addEventListener("change", () => {
    state.puzataShown = state.puzataLimit;
    renderPuzata();
  });
  $("#puzataLoadMoreBtn")?.addEventListener("click", () => {
    state.puzataShown += state.puzataLimit;
    renderPuzata();
  });
  $("#puzataSyncBtn")?.addEventListener("click", syncPuzataNow);
  $("#puzataExportJsonBtn")?.addEventListener("click", exportPuzataJson);

  // Glovo tab controls
  renderGlovoSortOptions();
  $$("#glovoViewBar .quick-filter-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$("#glovoViewBar .quick-filter-chip").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.glovoView = btn.dataset.gview || "dishes";
      state.glovoShown = state.glovoLimit;
      renderGlovoSortOptions();
      renderGlovo();
    });
  });
  $("#glovoFreeDeliveryChip")?.addEventListener("click", () => {
    state.glovoFreeDelivery = !state.glovoFreeDelivery;
    $("#glovoFreeDeliveryChip").classList.toggle("active", state.glovoFreeDelivery);
    state.glovoShown = state.glovoLimit;
    renderGlovo();
  });
  $("#glovoNoPrimeOnlyChip")?.addEventListener("click", () => {
    state.glovoNoPrimeOnly = !state.glovoNoPrimeOnly;
    $("#glovoNoPrimeOnlyChip").classList.toggle("active", state.glovoNoPrimeOnly);
    state.glovoShown = state.glovoLimit;
    renderGlovo();
  });
  $("#glovoHotChip")?.addEventListener("click", () => {
    state.glovoHotOnly = !state.glovoHotOnly;
    $("#glovoHotChip").classList.toggle("active", state.glovoHotOnly);
    state.glovoShown = state.glovoLimit;
    renderGlovo();
  });
  $("#glovoSearch")?.addEventListener("input", () => {
    clearTimeout(state.glovoSearchTimer);
    state.glovoSearchTimer = setTimeout(() => {
      state.glovoShown = state.glovoLimit;
      renderGlovo();
    }, 200);
  });
  ["#glovoCuisineSelect", "#glovoStoreSelect", "#glovoMinDiscount", "#glovoSortSelect"].forEach((id) => {
    $(id)?.addEventListener("change", () => {
      state.glovoShown = state.glovoLimit;
      renderGlovo();
    });
  });
  $("#glovoMaxPrice")?.addEventListener("input", () => {
    clearTimeout(state.glovoSearchTimer);
    state.glovoSearchTimer = setTimeout(() => {
      state.glovoShown = state.glovoLimit;
      renderGlovo();
    }, 250);
  });
  $("#glovoLoadMoreBtn")?.addEventListener("click", () => {
    state.glovoShown += state.glovoLimit;
    renderGlovo();
  });
  $("#glovoSyncBtn")?.addEventListener("click", syncGlovoNow);
  $("#glovoExportJsonBtn")?.addEventListener("click", exportGlovoJson);
  $("#glovoGrid")?.addEventListener("click", (e) => {
    const btn = e.target.closest(".glovo-open-menu-btn");
    if (!btn || !btn.dataset.slug) return;
    $("#glovoStoreSelect").value = btn.dataset.slug;
    state.glovoView = "dishes";
    state.glovoShown = state.glovoLimit;
    $$("#glovoViewBar .quick-filter-chip").forEach((b) =>
      b.classList.toggle("active", b.dataset.gview === "dishes")
    );
    renderGlovoSortOptions();
    renderGlovo();
  });

  $("#syncAllBtn").addEventListener("click", () => runSync("all"));
  $("#atbFileInput").addEventListener("change", (e) => {
    const file = e.target.files?.[0];
    if (file) uploadAtbHtml(file);
    e.target.value = "";
  });

  $$(".store-checks input").forEach((el) =>
    el.addEventListener("change", () => loadDiscounts(false))
  );
  $("#categorySelect").addEventListener("change", (e) => selectCategory(e.target.value, ""));
  const applyNonFoodChange = () => {
    const exSet = new Set(getActiveExcludedCategories());
    if (exSet.has(state.selectedCategory)) {
      state.selectedCategory = "";
      state.selectedSubcategory = "";
      state.selectedDiscountBrand = "";
      $("#categorySelect").value = "";
    }
    saveNonFoodPrefs();
    renderCategorySelect();
    renderCatalogTree();
    renderSubcatBar();
    renderActiveFilters();
    loadDiscounts(false);
  };

  $("#foodOnlyChip").addEventListener("click", () => {
    if (!state.hideNonFoodEnabled && state.excludedCategories.length === 0) {
      state.excludedCategories = [...DEFAULT_EXCLUDED_NONFOOD];
    }
    state.hideNonFoodEnabled = !state.hideNonFoodEnabled;
    applyNonFoodChange();
  });

  $("#nonFoodSettingsBtn").addEventListener("click", () => {
    $("#nonFoodPanel")?.classList.toggle("hidden");
  });

  $$(".nonfood-cat-chk").forEach((chk) => {
    chk.addEventListener("change", () => {
      state.excludedCategories = $$(".nonfood-cat-chk:checked").map((el) => el.value);
      state.hideNonFoodEnabled = state.excludedCategories.length > 0;
      applyNonFoodChange();
    });
  });
  $("#hotDealsChip").addEventListener("click", () => {
    const active = $("#hotDealsChip").classList.toggle("active");
    $("#minDiscountRange").value = active ? "40" : "0";
    $("#minDiscountVal").textContent = active ? "40%" : "0%";
    renderActiveFilters();
    loadDiscounts(false);
  });
  $("#toggleCatalogBtn").addEventListener("click", () => {
    $("#catalogSidebar").classList.add("open");
    $("#catalogBackdrop").classList.remove("hidden");
  });
  $("#closeCatalogBtn").addEventListener("click", closeMobileCatalog);
  $("#catalogBackdrop").addEventListener("click", closeMobileCatalog);
  $("#exportPromosJsonBtn")?.addEventListener("click", exportDiscountsJson);

  $("#copyCartBtn").addEventListener("click", async () => {
    if (!state.cart.length) return;
    const lines = [];
    for (const s of STORE_ORDER) {
      const list = state.cart.filter((x) => x.store === s.id);
      if (!list.length) continue;
      const sum = list.reduce((a, x) => a + x.price * (x.qty || 1), 0);
      lines.push(`=== ${s.label} (${fmtPrice(sum)}) ===`);
      for (const it of list) {
        lines.push(`${it.bought ? "[x]" : "[ ]"} ${it.title} x${it.qty || 1} — ${fmtPrice(it.price * (it.qty || 1))}`);
      }
      lines.push("");
    }
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      showToast("Список покупок скопирован в буфер обмена");
    } catch (_) {
      showToast("Не удалось скопировать список", "warn");
    }
  });
  $("#clearBoughtBtn").addEventListener("click", () => {
    state.cart = state.cart.filter((x) => !x.bought);
    saveCart();
    renderCart();
  });
  $("#clearCartBtn").addEventListener("click", () => {
    state.cart = [];
    saveCart();
    renderCart();
    loadDiscounts(false);
  });

  // Delegate compare & budget cart button clicks
  $("#tab-compare").addEventListener("click", (e) => {
    const btn = e.target.closest(".add-cart-btn");
    if (btn && btn.dataset.cartKey) toggleCartItemByKey(btn.dataset.cartKey);
  });
  $("#tab-budget").addEventListener("click", (e) => {
    const btn = e.target.closest(".add-cart-btn");
    if (btn && btn.dataset.cartKey) toggleCartItemByKey(btn.dataset.cartKey);
  });
  $$("#budgetStoreBar .quick-filter-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$("#budgetStoreBar .quick-filter-chip").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.budgetStore = btn.dataset.bstore || "all";
      state.budgetTableChoices = {};
      state.recipeSlotOverrides = {};
      renderBudgetCooking();
    });
  });
  $$("#budgetCarbSortBar .subcat-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$("#budgetCarbSortBar .subcat-chip").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.budgetCarbSort = btn.dataset.csort || "kcal";
      renderBudgetCooking();
    });
  });

  // Back to top button
  const btt = $("#backToTopBtn");
  window.addEventListener("scroll", () => {
    if (btt) btt.classList.toggle("hidden", window.scrollY < 450);
  });
  if (btt) btt.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  $("#baseUnitSelect").addEventListener("change", () => loadDiscounts(false));
  $("#sortSelect").addEventListener("change", () => loadDiscounts(false));
  $("#maxPriceInput").addEventListener("input", () => {
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(() => loadDiscounts(false), 300);
  });
  $("#minDiscountRange").addEventListener("input", (e) => {
    $("#minDiscountVal").textContent = `${e.target.value}%`;
  });
  $("#minDiscountRange").addEventListener("change", () => loadDiscounts(false));
  $("#discountSearch").addEventListener("input", () => {
    clearTimeout(state.searchTimer);
    state.searchTimer = setTimeout(() => loadDiscounts(false), 260);
  });
  $("#loadMoreBtn").addEventListener("click", () => {
    state.offset += state.limit;
    loadDiscounts(true);
  });

  $("#compareForm").addEventListener("submit", (e) => {
    e.preventDefault();
    runCompare($("#compareInput").value);
  });
  $("#promoOnlyCompareCheck").addEventListener("change", () => {
    const q = $("#compareInput").value.trim();
    if (q.length >= 2) runCompare(q, null, false);
  });
  $("#compareUnitFilter").addEventListener("change", () => {
    const q = $("#compareInput").value.trim();
    if (q.length >= 2) runCompare(q, null, false);
  });
  $$(".compare-store-checks input").forEach((el) =>
    el.addEventListener("change", () => {
      const q = $("#compareInput").value.trim();
      if (q.length >= 2) runCompare(q, null, false);
    })
  );
  $("#compareGroupSort").addEventListener("change", () => renderCompareResults());
  $("#compareTableSort").addEventListener("change", (e) => {
    const val = e.target.value;
    const idx = val.lastIndexOf("_");
    state.tableSortCol = val.slice(0, idx);
    state.tableSortDir = val.slice(idx + 1);
    renderCompareResults();
  });
  $$(".compare-table th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.sortCol;
      if (state.tableSortCol === col) {
        state.tableSortDir = state.tableSortDir === "asc" ? "desc" : "asc";
      } else {
        state.tableSortCol = col;
        state.tableSortDir = col === "discount" ? "desc" : "asc";
      }
      const key = `${state.tableSortCol}_${state.tableSortDir}`;
      const sel = $("#compareTableSort");
      if ([...sel.options].some((o) => o.value === key)) sel.value = key;
      renderCompareResults();
    });
  });
  $$(".quick-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      $("#compareInput").value = chip.dataset.q;
      runCompare(chip.dataset.q);
    });
  });
}

async function detectMode() {
  const forceStatic = location.hostname.endsWith("github.io") || location.protocol === "file:";
  if (!forceStatic) {
    try {
      const r = await fetch("/api/stats");
      const ct = r.headers.get("content-type") || "";
      if (r.ok && ct.includes("application/json")) {
        state.staticMode = false;
        return;
      }
    } catch (_) {
      // Fallback to static snapshot
    }
  }

  state.staticMode = true;
  const rSnap = await fetch("./data/snapshot.json");
  state.snapshot = await rSnap.json();
  for (const it of state.snapshot.items || []) {
    it._search = `${it.title} ${it.brand || ""} ${it.category_unified || ""}`.toLowerCase();
  }

  // Adapt topbar & compare options for cloud/mobile static mode
  const fileBtn = $(".btn-file");
  if (fileBtn) fileBtn.classList.add("hidden");
  const syncBtn = $("#syncAllBtn");
  if (syncBtn) {
    syncBtn.textContent = `Облако • ${state.snapshot.generated_at || "актуально"} ↗`;
    syncBtn.title = "Открыть GitHub Actions для ручного обновления цен";
    syncBtn.onclick = () => window.open(GITHUB_ACTIONS_URL, "_blank", "noopener");
  }
  const liveLabel = $("#liveSearchCheck")?.closest("label");
  if (liveLabel) liveLabel.classList.add("hidden");
}

(async function init() {
  loadCart();
  loadNonFoodPrefs();
  bindEvents();
  await detectMode();
  await fetchStats();
  await loadDiscounts(false);
  await loadBudgetCooking();
  renderCart();
  loadGlovoData(false);
  loadPuzataData(false);
})();
