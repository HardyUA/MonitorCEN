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
};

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

  const filtered = all.filter((it) => {
    if (opts.promoOnly && !(it.is_promo || it.discount_pct > 0)) return false;
    if (storeSet && !storeSet.has(it.store)) return false;
    if (opts.category && it.category_unified !== opts.category) return false;
    if (opts.baseUnit && it.base_unit !== opts.baseUnit) return false;
    if (opts.minDiscount > 0 && (it.discount_pct || 0) < opts.minDiscount) return false;
    if (opts.maxPrice > 0 && it.price > opts.maxPrice) return false;
    if (plan.termGroups.length || plan.excludeTerms.length) {
      if (!staticItemMatches(it, plan.termGroups, plan.excludeTerms)) return false;
    }
    return true;
  });

  const s = opts.sort || "discount_desc";
  filtered.sort((a, b) => {
    if (s === "discount_asc") return (a.discount_pct - b.discount_pct) || (a.unit_price - b.unit_price);
    if (s === "unit_price_asc") return (a.unit_price - b.unit_price) || (b.discount_pct - a.discount_pct);
    if (s === "unit_price_desc") return (b.unit_price - a.unit_price) || (b.discount_pct - a.discount_pct);
    if (s === "price_asc") return (a.price - b.price) || (a.unit_price - b.unit_price);
    if (s === "price_desc") return (b.price - a.price) || (b.discount_pct - a.discount_pct);
    if (s === "savings_desc") return (b.savings_uah - a.savings_uah) || (b.discount_pct - a.discount_pct);
    if (s === "savings_unit_desc") {
      const sa = a.old_unit_price ? a.old_unit_price - a.unit_price : 0;
      const sb = b.old_unit_price ? b.old_unit_price - b.unit_price : 0;
      return (sb - sa) || (b.discount_pct - a.discount_pct);
    }
    if (s === "title_asc") return a.title.localeCompare(b.title, "uk");
    if (s === "brand_asc") return (a.brand || "яяя").localeCompare(b.brand || "яяя", "uk");
    if (s === "updated_desc") return String(b.updated_at || "").localeCompare(String(a.updated_at || ""));
    return (b.discount_pct - a.discount_pct) || (b.savings_uah - a.savings_uah) || (a.unit_price - b.unit_price);
  });

  return {
    total: filtered.length,
    limit: opts.limit,
    offset: opts.offset,
    items: filtered.slice(opts.offset, opts.offset + opts.limit),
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
  const catSelect = $("#categorySelect");
  const prevCat = catSelect.value;
  catSelect.innerHTML =
    `<option value="">Все категории (${data.total_promos})</option>` +
    data.categories
      .map((c) => `<option value="${escapeHtml(c.name)}">${escapeHtml(c.name)} (${c.count})</option>`)
      .join("");
  catSelect.value = prevCat;
}

function renderProductCard(p) {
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
    ? `<a class="product-link-btn" href="${escapeHtml(p.product_url)}" target="_blank" rel="noopener noreferrer">Открыть в ${escapeHtml(p.store_label)} ↗</a>`
    : "";

  return `
    <article class="product-card">
      <div class="card-media">
        <span class="store-pill ${p.store}">${escapeHtml(p.store_label)}</span>
        ${discountHtml}
        ${imgHtml}
      </div>
      <div class="card-body">
        <div class="card-cat">
          <span>${escapeHtml(p.category_unified)}</span>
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
        ${storeBtnHtml}
      </div>
    </article>
  `;
}

async function loadDiscounts(append = false) {
  if (!append) {
    state.offset = 0;
    state.items = [];
  }

  const stores = getSelectedStores();
  const params = new URLSearchParams({
    limit: String(state.limit),
    offset: String(state.offset),
    min_discount: $("#minDiscountRange").value,
    sort: $("#sortSelect").value,
    promo_only: "true",
  });
  if (stores.length > 0) params.set("stores", stores.join(","));
  const cat = $("#categorySelect").value;
  if (cat) params.set("category", cat);
  const unit = $("#baseUnitSelect").value;
  if (unit) params.set("base_unit", unit);
  const maxPrice = $("#maxPriceInput").value.trim();
  if (maxPrice && Number(maxPrice) > 0) params.set("max_price", maxPrice);
  const q = $("#discountSearch").value.trim();
  if (q) params.set("q", q);

  let data;
  if (state.staticMode) {
    data = staticQueryDiscounts({
      stores,
      category: cat,
      baseUnit: unit,
      minDiscount: Number($("#minDiscountRange").value || 0),
      maxPrice: maxPrice ? Number(maxPrice) : 0,
      q,
      promoOnly: true,
      sort: $("#sortSelect").value,
      limit: state.limit,
      offset: state.offset,
    });
  } else {
    const res = await fetch(`/api/discounts?${params.toString()}`);
    data = await res.json();
  }
  state.total = data.total;
  state.items = append ? state.items.concat(data.items) : data.items;

  $("#discountsCount").textContent =
    data.total > 0
      ? `Найдено акций: ${data.total} (показано ${state.items.length})`
      : "Акции не найдены. Нажмите «Обновить все магазины» или ослабьте фильтры.";

  $("#discountsGrid").innerHTML = state.items.map(renderProductCard).join("");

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
      ${linkBtn}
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

function bindEvents() {
  // Tabs
  $$(".tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      $$(".tab").forEach((t) => t.classList.remove("active"));
      $$(".tab-panel").forEach((p) => p.classList.remove("active"));
      tab.classList.add("active");
      $(`#tab-${tab.dataset.tab}`).classList.add("active");
    });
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
  $("#categorySelect").addEventListener("change", () => loadDiscounts(false));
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
  bindEvents();
  await detectMode();
  await fetchStats();
  await loadDiscounts(false);
})();
