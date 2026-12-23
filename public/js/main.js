/* SETPOINT — логіка сайту: товари, фільтри, кошик, замовлення, підписка */
(() => {
  const API = "/api";
  const FREE_SHIPPING = 3000; // грн
  const BUNDLE_ID = 9;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const money = (v) => Math.round(v).toLocaleString("uk-UA") + "\u00a0₴";
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  /* ---------- Пошук: нормалізація та збіг ---------- */
  const norm = (s) => String(s ?? "").toLowerCase().replace(/['`ʼ‘]/g, "’").replace(/ё/g, "е").trim();
  const haystack = (p) => norm([p.name, p.spec1, p.spec2, p.category, p.keywords].join(" "));
  const matches = (p, q) => norm(q).split(/\s+/).filter(Boolean).every((w) => haystack(p).includes(w));
  const highlight = (text, q) => {
    let html = esc(text);
    norm(q).split(/\s+/).filter((w) => w.length > 1).forEach((w) => {
      const re = new RegExp("(" + w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "gi");
      html = html.replace(re, "<mark>$1</mark>");
    });
    return html;
  };
  const isCatalog = () => !!document.querySelector("[data-catalog]");

  let products = [];
  let serverOnline = false;
  let user = null; // користувач, який увійшов в акаунт

  /* ---------- Кошик (localStorage) ---------- */
  const store = {
    get() { try { return JSON.parse(localStorage.getItem("setpoint-cart")) || {}; } catch { return {}; } },
    set(cart) { try { localStorage.setItem("setpoint-cart", JSON.stringify(cart)); } catch {} }
  };
  let cart = store.get();

  /* ---------- Промокод (зберігається в браузері до оформлення замовлення) ---------- */
  const promoStore = {
    get() { try { return JSON.parse(localStorage.getItem("setpoint-promo")) || null; } catch { return null; } },
    set(v) { try { v ? localStorage.setItem("setpoint-promo", JSON.stringify(v)) : localStorage.removeItem("setpoint-promo"); } catch {} }
  };
  let promo = promoStore.get(); // { code, pct }

  const byId = (id) => products.find((p) => p.id === Number(id));

  function setQty(id, qty) {
    if (qty <= 0) delete cart[id]; else cart[id] = qty;
    store.set(cart);
    const note = $("#checkoutMsg"); // почали новий кошик: подяка за попереднє замовлення вже не потрібна
    if (note) note.textContent = "";
    renderCart();
  }
  function addToCart(id) { setQty(id, (cart[id] || 0) + 1); }

  /* ---------- Зображення з запасним варіантом ---------- */
  function mediaHTML(src, label, extra = "") {
    return `<div class="media ${extra}" data-label="${esc(label)}">
      <img src="${esc(src)}" alt="${esc(label)}" loading="lazy" onerror="this.parentElement.classList.add('is-missing')">
    </div>`;
  }
  // Статичні зображення в HTML
  $$(".media img").forEach((img) => {
    const fail = () => img.parentElement.classList.add("is-missing");
    if (img.complete && img.naturalWidth === 0) fail(); else img.addEventListener("error", fail);
  });
  $$("img[data-icon]").forEach((img) => img.addEventListener("error", () => img.remove()));

  /* ---------- Відгуки: сховище та рейтинг ---------- */
  const localReviews = {
    key: (id) => "setpoint-reviews-" + id,
    get(id) { try { return JSON.parse(localStorage.getItem(this.key(id))) || []; } catch { return []; } },
    add(id, r) { const list = [r, ...this.get(id)]; try { localStorage.setItem(this.key(id), JSON.stringify(list)); } catch {} return r; }
  };
  function ratingOf(p) {
    if (serverOnline) return { avg: p.rating || 0, count: p.reviews_count || 0 };
    const list = localReviews.get(p.id);
    const avg = list.length ? list.reduce((s, r) => s + r.rating, 0) / list.length : 0;
    return { avg: Math.round(avg * 10) / 10, count: list.length };
  }
  const plural = (n) => {
    const a = n % 10, b = n % 100;
    return a === 1 && b !== 11 ? "відгук" : a >= 2 && a <= 4 && (b < 12 || b > 14) ? "відгуки" : "відгуків";
  };
  const starsHTML = (v) => {
    const full = Math.round(v);
    return `<span class="stars" aria-label="Оцінка ${v} з 5">${"★".repeat(full)}<span class="stars__off">${"★".repeat(5 - full)}</span></span>`;
  };
  const ratingLine = (p) => {
    const r = ratingOf(p);
    return r.count ? `<a class="rating-line" href="product.html?id=${p.id}#reviews">${starsHTML(r.avg)} ${String(r.avg).replace(".", ",")} · ${r.count} ${plural(r.count)}</a>` : "";
  };

  /* ---------- Картка товару ---------- */
  const productUrl = (p) => (p.category === "Набори" ? "bundles.html" : `product.html?id=${p.id}`);
  function productHTML(p) {
    const url = productUrl(p);
    return `<article class="product">
      <a href="${url}" class="product__link" aria-label="${esc(p.name)} — детальніше">${mediaHTML(p.image, p.name, "media--contain")}</a>
      <div class="product__title">
        <h3 class="product__name"><a href="${url}">${esc(p.name)}</a></h3>
        <span class="product__price">${money(p.price)}</span>
      </div>
      ${ratingLine(p)}
      <p class="product__spec">${esc(p.spec1)}</p>
      <p class="product__spec">${esc(p.spec2)}</p>
      <button class="product__add" data-add="${p.id}" type="button">
        <span>Додати до кошика</span><span>+</span>
      </button>
    </article>`;
  }

  /* ---------- Каталог: фільтри, сортування, пошук ---------- */
  const params = new URLSearchParams(location.search);
  const state = { category: params.get("category") || "all", sort: "popular", q: params.get("q") || "" };

  function renderGrid(grid) {
    let list = products.filter((p) => p.category !== "Набори");
    const limit = Number(grid.dataset.limit) || 0;
    if (grid.dataset.ids) { // конкретні товари в заданому порядку (напр. «Товари до статті»)
      list = grid.dataset.ids.split(",").map((id) => byId(id)).filter(Boolean);
    }

    if (grid.hasAttribute("data-catalog")) {
      if (state.category !== "all") list = list.filter((p) => p.category === state.category);
      if (state.q) list = list.filter((p) => matches(p, state.q));
      const sorters = {
        popular: (a, b) => b.popularity - a.popularity,
        "price-asc": (a, b) => a.price - b.price,
        "price-desc": (a, b) => b.price - a.price,
        name: (a, b) => a.name.localeCompare(b.name, "uk")
      };
      list = [...list].sort(sorters[state.sort]);
    }
    if (limit) list = list.slice(0, limit);

    if (grid.hasAttribute("data-catalog")) {
      const note = $("#searchNote");
      if (note) {
        note.hidden = !state.q;
        if (state.q) note.innerHTML = `Знайдено ${list.length} за запитом «${esc(state.q)}» <button type="button" data-clear-search>Скинути пошук</button>`;
      }
    }
    grid.innerHTML = list.length
      ? list.map(productHTML).join("")
      : `<p class="empty">Нічого не знайдено${state.q ? ` за запитом «${esc(state.q)}»` : ""}.</p>`;
  }

  function initCatalog() {
    const chips = $("#chips");
    if (!chips) return;
    const all = products.filter((p) => p.category !== "Набори");
    const cats = [...new Set(all.map((p) => p.category))];
    $$("[data-count]").forEach((el) => (el.textContent = all.length));

    const chip = (value, label) =>
      `<button type="button" class="chip ${state.category === value ? "is-active" : ""}" data-cat="${esc(value)}">${esc(label)}</button>`;
    const draw = () => {
      chips.innerHTML = chip("all", `Усі товари (${all.length})`) + cats.map((c) => chip(c, c)).join("");
    };
    draw();

    chips.addEventListener("click", (e) => {
      const b = e.target.closest("[data-cat]");
      if (!b) return;
      state.category = b.dataset.cat;
      draw();
      $$("[data-products]").forEach(renderGrid);
    });
    const cs = $("#catalogSearch");
    if (cs) {
      cs.value = state.q;
      cs.addEventListener("input", () => setQuery(cs.value));
    }
    $("#sort")?.addEventListener("change", (e) => {
      state.sort = e.target.value;
      $$("[data-products]").forEach(renderGrid);
    });
  }

  /* ---------- Кошик: панель ---------- */
  const drawer = $("#cart");
  const overlay = $("#overlay");

  function openCart() { drawer.classList.add("is-open"); overlay.classList.add("is-open"); drawer.setAttribute("aria-hidden", "false"); }
  function closeCart() { drawer.classList.remove("is-open"); overlay.classList.remove("is-open"); drawer.setAttribute("aria-hidden", "true"); }

  function renderCart() {
    const entries = Object.entries(cart).filter(([id]) => byId(id));
    const count = entries.reduce((s, [, q]) => s + q, 0);
    const subtotal = entries.reduce((s, [id, q]) => s + byId(id).price * q, 0);
    const discount = promo && subtotal ? Math.round((subtotal * promo.pct) / 100) : 0;
    const total = subtotal - discount;
    $$("[data-cart-count]").forEach((el) => (el.textContent = count));

    const list = $("#cartItems");
    if (!list) return;
    list.innerHTML = entries.length
      ? entries.map(([id, q]) => {
          const p = byId(id);
          return `<div class="cart-item">
            ${mediaHTML(p.image, p.name, "media--contain")}
            <div>
              <div class="cart-item__name">${esc(p.name)}</div>
              <div class="cart-item__price">${money(p.price)} × ${q} = ${money(p.price * q)}</div>
            </div>
            <div class="qty">
              <button type="button" data-dec="${id}" aria-label="Менше">−</button>
              <span>${q}</span>
              <button type="button" data-inc="${id}" aria-label="Більше">+</button>
            </div>
          </div>`;
        }).join("")
      : `<p class="cart__empty">Кошик порожній. Додайте товари з каталогу.</p>`;

    $("#cartTotal").textContent = money(total);
    $("#cartSumRows").hidden = !discount;
    $("#cartSubtotal").textContent = money(subtotal);
    $("#cartDiscount").textContent = "−" + money(discount);
    $("#promo").hidden = entries.length === 0;
    $("#promoField").hidden = !!promo;
    $("#promoApplied").hidden = !promo;
    if (promo) {
      $("#promoCodeText").textContent = promo.code;
      $("#promoPct").textContent = promo.pct;
    }
    const left = FREE_SHIPPING - total;
    $("#cartShip").textContent = left > 0
      ? `До безкоштовної доставки залишилось ${money(left)}`
      : "Безкоштовна доставка ✓";
    $("#cartBar").style.width = Math.min(100, (total / FREE_SHIPPING) * 100) + "%";
    $("#checkout").hidden = entries.length === 0;
  }

  /* ---------- Події ---------- */
  document.addEventListener("click", (e) => {
    const add = e.target.closest("[data-add]");
    if (add) {
      addToCart(add.dataset.add);
      const label = add.querySelector("span");
      if (add.classList.contains("add-mini")) {
        add.classList.add("is-added"); add.textContent = "✓";
        setTimeout(() => { add.classList.remove("is-added"); add.textContent = "+"; }, 1000);
      } else if (label) {
        add.classList.add("is-added");
        label.textContent = "Додано ✓";
        setTimeout(() => { add.classList.remove("is-added"); label.textContent = "Додати до кошика"; }, 1200);
      }
      return;
    }
    const inc = e.target.closest("[data-inc]");
    if (inc) return setQty(inc.dataset.inc, (cart[inc.dataset.inc] || 0) + 1);
    const dec = e.target.closest("[data-dec]");
    if (dec) return setQty(dec.dataset.dec, (cart[dec.dataset.dec] || 0) - 1);

    const pq = e.target.closest("[data-pqty]");
    if (pq) {
      const el = $("#pqty");
      el.textContent = Math.min(99, Math.max(1, Number(el.textContent) + Number(pq.dataset.pqty)));
      return;
    }
    const pdpAdd = e.target.closest("#pdpAdd");
    if (pdpAdd) {
      const id = pdpAdd.dataset.id;
      setQty(id, (cart[id] || 0) + Number($("#pqty").textContent));
      return openCart();
    }
    const copy = e.target.closest("[data-copy]");
    if (copy) {
      const done = () => { copy.textContent = "Скопійовано ✓"; setTimeout(() => (copy.textContent = "Копіювати"), 1500); };
      if (navigator.clipboard) navigator.clipboard.writeText(copy.dataset.copy).then(done, done); else done();
      return;
    }
    if (e.target.closest("[data-open-cart]")) return openCart();
    if (e.target.closest("[data-close-cart]") || e.target === overlay) return closeCart();

    if (e.target.closest("[data-buy-bundle]")) { addToCart(BUNDLE_ID); return openCart(); }

    if (e.target.closest("[data-search]")) return toggleSearch();
    if (e.target.closest("[data-clear-search]")) return setQuery("");
    if (e.target.closest("[data-menu]")) return toggleMenu();
    if (!e.target.closest(".nav")) toggleMenu(false);
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeCart(); toggleSearch(false); toggleMenu(false); }
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
    if (e.key === "/" && !typing) { e.preventDefault(); toggleSearch(true); }
  });

  /* ---------- Мобільне меню ---------- */
  function toggleMenu(force) {
    const nav = $(".nav"), btn = $("[data-menu]");
    if (!nav || !btn) return;
    const open = force ?? !nav.classList.contains("is-open");
    nav.classList.toggle("is-open", open);
    btn.textContent = open ? "✕" : "☰";
    btn.setAttribute("aria-expanded", String(open));
  }
  window.addEventListener("resize", () => { if (window.innerWidth > 900) toggleMenu(false); });

  /* ---------- Пошук у шапці (живі результати) ---------- */
  const searchPanel = $("#searchPanel");
  const searchInput = $("#searchInput");
  const searchResults = $("#searchResults");

  function toggleSearch(force) {
    if (!searchPanel) return;
    const open = force ?? !searchPanel.classList.contains("is-open");
    searchPanel.classList.toggle("is-open", open);
    if (open) { searchInput.focus(); searchInput.select(); renderSearch(); }
  }

  function renderSearch() {
    const q = searchInput.value.trim();
    if (!q) { searchResults.innerHTML = ""; return; }
    const found = products.filter((p) => matches(p, q));
    if (!found.length) {
      searchResults.innerHTML = `<p class="search-empty">Нічого не знайдено за запитом «${esc(q)}». Спробуйте: протеїн, креатин, магній, омега.</p>`;
      return;
    }
    searchResults.innerHTML = found.slice(0, 6).map((p) => {
      const link = productUrl(p);
      return `<div class="search-hit">
        ${mediaHTML(p.image, p.name, "media--contain")}
        <a href="${link}">
          <div class="search-hit__name">${highlight(p.name, q)}</div>
          <div class="search-hit__cat">${esc(p.category)} · ${esc(p.spec2)}</div>
        </a>
        <span class="search-hit__price">${money(p.price)}</span>
        <button type="button" class="add-mini" data-add="${p.id}" aria-label="Додати ${esc(p.name)} до кошика">+</button>
      </div>`;
    }).join("") + `<a class="search-all" href="catalog.html?q=${encodeURIComponent(q)}">Показати всі результати (${found.length}) ↗</a>`;
  }

  function setQuery(q) {
    state.q = q.trim();
    if (searchInput && searchInput.value !== q) searchInput.value = q;
    const cs = $("#catalogSearch");
    if (cs && cs.value !== q) cs.value = q;
    if (isCatalog()) {
      const url = new URL(location.href);
      state.q ? url.searchParams.set("q", state.q) : url.searchParams.delete("q");
      history.replaceState(null, "", url);
      $$("[data-products]").forEach(renderGrid);
    }
  }

  if (searchInput) {
    searchInput.value = state.q;
    searchInput.addEventListener("input", () => {
      renderSearch();
      if (isCatalog()) setQuery(searchInput.value);
    });
    $("#searchForm").addEventListener("submit", (e) => {
      if (!searchInput.value.trim()) { e.preventDefault(); return; }
      if (isCatalog()) {           // уже в каталозі — фільтруємо без перезавантаження
        e.preventDefault();
        setQuery(searchInput.value);
        toggleSearch(false);
        $("[data-catalog]").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    });
  }

  /* ---------- Оформлення замовлення ---------- */
  $("#checkout")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const form = e.currentTarget;
    const msg = $("#checkoutMsg");
    const btn = $("button[type=submit]", form);
    const data = Object.fromEntries(new FormData(form));
    data.items = Object.entries(cart).filter(([id]) => byId(id)).map(([id, q]) => ({ product_id: Number(id), quantity: q }));
    if (promo) data.promo_code = promo.code;

    msg.className = "form-msg";
    if (!serverOnline) {
      msg.classList.add("is-error");
      msg.textContent = "Щоб оформити замовлення, запустіть сервер: python app.py";
      return;
    }
    btn.disabled = true;
    msg.textContent = "Надсилаємо…";
    try {
      const res = await fetch(`${API}/orders`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data)
      });
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || "Помилка сервера");
      msg.classList.add("is-ok");
      msg.textContent = `Дякуємо! Замовлення №${out.order_id} на ${money(out.total)} прийнято.` +
        (out.discount ? ` Знижка за промокодом: −${money(out.discount)}.` : "") +
        " Ми зателефонуємо вам." + (user ? " Замовлення видно у вашому кабінеті." : "");
      cart = {}; store.set(cart); promo = null; promoStore.set(null);
      form.reset(); renderCart(); fillUserFields();
    } catch (err) {
      msg.classList.add("is-error");
      msg.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  });

  /* ---------- Промокод у кошику ---------- */
  async function applyPromo() {
    const input = $("#promoInput");
    const msg = $("#promoMsg");
    const code = input.value.trim().toUpperCase();
    msg.className = "form-msg";
    if (!code) { msg.classList.add("is-error"); msg.textContent = "Введіть промокод"; return; }
    if (!serverOnline) { msg.classList.add("is-error"); msg.textContent = "Щоб застосувати промокод, запустіть сайт через start.bat"; return; }
    const btn = $("#promoApply");
    btn.disabled = true;
    try {
      const phone = $("#checkout [name=phone]")?.value || "";
      const res = await fetch(`${API}/promo/check`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, phone }), credentials: "same-origin"
      });
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || "Промокод не підходить");
      promo = { code: out.code, pct: out.discount_percent };
      promoStore.set(promo);
      input.value = "";
      msg.classList.add("is-ok");
      msg.textContent = `Знижку −${promo.pct}% застосовано ✓`;
      renderCart();
    } catch (err) {
      msg.classList.add("is-error");
      msg.textContent = err.message;
    } finally {
      btn.disabled = false;
    }
  }
  $("#promoApply")?.addEventListener("click", applyPromo);
  $("#promoInput")?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); applyPromo(); } });
  $("#promoRemove")?.addEventListener("click", () => {
    promo = null; promoStore.set(null);
    $("#promoMsg").textContent = "";
    renderCart();
  });

  /* ---------- Підписка ---------- */
  $$("[data-subscribe]").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = $(".form-msg", form);
      const email = $("input[type=email]", form).value.trim();
      msg.className = "form-msg";
      try {
        if (!serverOnline) throw new Error("Сервер не запущено (python app.py)");
        const res = await fetch(`${API}/subscribe`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email })
        });
        const out = await res.json();
        if (!res.ok) throw new Error(out.error || "Помилка");
        form.reset();
        if (out.already_used) {
          msg.classList.add("is-ok");
          msg.textContent = "Ви вже підписані й використали знижку за підписку. Дякуємо, що ви з нами!";
          return;
        }
        // Показуємо персональний промокод і одразу додаємо його в кошик
        promo = { code: out.code, pct: out.discount_percent };
        promoStore.set(promo);
        renderCart();
        msg.className = "form-msg promo-reveal";
        msg.innerHTML = `
          <span class="promo-reveal__title">Ваш промокод на −${out.discount_percent}% на перше замовлення:</span>
          <span class="promo-reveal__row">
            <b class="promo-reveal__code">${esc(out.code)}</b>
            <button type="button" class="promo-reveal__copy" data-copy="${esc(out.code)}">Копіювати</button>
          </span>
          <span class="promo-reveal__hint">Ми вже додали його в кошик — знижка застосується автоматично. Збережіть код, щоб не загубити.</span>`;
      } catch (err) {
        msg.classList.add("is-error");
        msg.textContent = err.message;
      }
    });
  });


  /* ---------- Сторінка товару ---------- */
  function initProductPage() {
    const root = $("#productPage");
    if (!root) return;
    const p = byId(params.get("id"));
    if (!p) {
      root.innerHTML = `<div class="pdp-empty"><h1>Товар не знайдено</h1>
        <p class="muted">Можливо, посилання застаріло.</p>
        <a class="btn btn--accent" href="catalog.html">До каталогу <span class="arrow">↗</span></a></div>`;
      return;
    }
    if (p.category === "Набори") { location.replace("bundles.html"); return; }
    document.title = `${p.name} — SETPOINT`;

    const facts = String(p.facts || "").split(";").filter(Boolean).map((r) => r.split("|"));
    root.innerHTML = `
      <nav class="crumbs" aria-label="Навігація">
        <a href="catalog.html">Каталог</a><span>/</span>
        <a href="catalog.html?category=${encodeURIComponent(p.category)}">${esc(p.category)}</a><span>/</span>
        <span>${esc(p.name)}</span>
      </nav>
      <div class="pdp">
        ${mediaHTML(p.image, p.name, "pdp__media")}
        <div class="pdp__info">
          <p class="eyebrow">${esc(p.category)}</p>
          <h1>${esc(p.name)}</h1>
          <div id="pdpRating"></div>
          <div class="pdp__price">${money(p.price)}</div>
          <p class="pdp__specs">${esc(p.spec1)}<br>${esc(p.spec2)}</p>
          <p class="pdp__desc">${esc(p.description || "")}</p>
          <div class="pdp__buy">
            <div class="qty qty--lg" aria-label="Кількість">
              <button type="button" data-pqty="-1" aria-label="Менше">−</button>
              <span id="pqty">1</span>
              <button type="button" data-pqty="1" aria-label="Більше">+</button>
            </div>
            <button class="btn btn--dark" id="pdpAdd" data-id="${p.id}" type="button">Додати до кошика <span class="arrow">↗</span></button>
          </div>
          <ul class="pdp__perks">
            <li>✓ Безкоштовна доставка від 3 000 ₴</li>
            <li>✓ 30 днів на повернення</li>
            <li>✓ Кожна партія перевірена</li>
          </ul>
          <div class="faq pdp__acc">
            <details open><summary>Склад та поживна цінність</summary>
              <table class="facts">${facts.map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")}</table>
            </details>
            <details><summary>Як приймати</summary><p>${esc(p.usage || "")}</p></details>
            <details><summary>Доставка та повернення</summary>
              <p>Відправляємо в день замовлення (до 15:00). Нова пошта — 1–3 дні, безкоштовно від 3 000 ₴.
              Нерозпечатаний товар можна повернути протягом 30 днів. <a href="delivery.html#delivery">Усі умови ↗</a></p>
            </details>
          </div>
          <p class="pdp__note">Дієтична добавка. Не перевищуйте рекомендовану добову дозу. Не є заміною повноцінного раціону.</p>
        </div>
      </div>`;

    const related = products
      .filter((x) => x.id !== p.id && x.category !== "Набори")
      .sort((a, b) => (b.category === p.category) - (a.category === p.category) || b.popularity - a.popularity)
      .slice(0, 4);
    $("#related").innerHTML = related.map(productHTML).join("");
    $("#relatedSection").hidden = false;
    initReviews(p);
  }

  /* ---------- Відгуки на сторінці товару ---------- */
  async function initReviews(p) {
    const section = $("#reviews");
    if (!section) return;
    section.hidden = false;
    let list = [];

    const fmtDate = (d) => {
      const date = new Date(String(d).replace(" ", "T") + (String(d).includes("Z") ? "" : "Z"));
      return isNaN(date) ? "" : date.toLocaleDateString("uk-UA", { day: "numeric", month: "long", year: "numeric" });
    };

    function draw() {
      const count = list.length;
      const avg = count ? Math.round((list.reduce((s, r) => s + r.rating, 0) / count) * 10) / 10 : 0;
      p.rating = avg; p.reviews_count = count;

      $("#pdpRating").innerHTML = count
        ? `<a class="rating-line rating-line--lg" href="#reviews">${starsHTML(avg)} ${String(avg).replace(".", ",")} · ${count} ${plural(count)}</a>`
        : `<a class="rating-line rating-line--lg" href="#reviews">Ще немає відгуків — будьте першим</a>`;

      const bars = [5, 4, 3, 2, 1].map((n) => {
        const c = list.filter((r) => r.rating === n).length;
        return `<div class="bar"><span>${n} ★</span><i><b style="width:${count ? (c / count) * 100 : 0}%"></b></i><span>${c}</span></div>`;
      }).join("");
      $("#reviewsSummary").innerHTML = count
        ? `<div class="reviews__avg"><strong>${String(avg).replace(".", ",")}</strong>${starsHTML(avg)}<span>${count} ${plural(count)}</span></div><div class="bars">${bars}</div>`
        : "";

      $("#reviewList").innerHTML = count
        ? list.map((r) => `<article class="review">
            <div class="review__top">${starsHTML(r.rating)}<time>${esc(fmtDate(r.created_at))}</time></div>
            <p>${esc(r.text).replace(/\n/g, "<br>")}</p>
            <strong>${esc(r.author)}</strong>
          </article>`).join("")
        : `<p class="review-empty">Відгуків поки немає. Спробували цей товар? Поділіться враженнями — це допоможе іншим з вибором.</p>`;
    }

    try {
      if (serverOnline) {
        const res = await fetch(`${API}/reviews?product_id=${p.id}`);
        list = await res.json();
      } else {
        list = localReviews.get(p.id);
      }
    } catch { list = []; }
    draw();

    const form = $("#reviewForm");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const msg = $("#reviewMsg");
      const btn = $("button[type=submit]", form);
      const data = Object.fromEntries(new FormData(form));
      msg.className = "form-msg";
      const rating = Number(data.rating);
      if (!rating) { msg.classList.add("is-error"); msg.textContent = "Оберіть оцінку — натисніть на зірку"; return; }
      if ((data.author || "").trim().length < 2) { msg.classList.add("is-error"); msg.textContent = "Вкажіть ім'я"; return; }
      if ((data.text || "").trim().length < 5) { msg.classList.add("is-error"); msg.textContent = "Напишіть хоча б кілька слів"; return; }

      btn.disabled = true;
      try {
        let saved;
        if (serverOnline) {
          const res = await fetch(`${API}/reviews`, {
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...data, rating, product_id: p.id })
          });
          saved = await res.json();
          if (!res.ok) throw new Error(saved.error || "Не вдалося зберегти відгук");
        } else {
          saved = localReviews.add(p.id, {
            id: Date.now(), author: data.author.trim(), rating, text: data.text.trim(),
            created_at: new Date().toISOString()
          });
        }
        list.unshift(saved);
        draw();
        form.reset();
        msg.classList.add("is-ok");
        msg.textContent = serverOnline ? "Дякуємо! Відгук опубліковано." : "Відгук збережено лише в цьому браузері. Запустіть сервер, щоб його бачили всі.";
      } catch (err) {
        msg.classList.add("is-error");
        msg.textContent = err.message;
      } finally {
        btn.disabled = false;
      }
    });

    if (location.hash === "#reviews") section.scrollIntoView();
  }

  /* ---------- Відстеження замовлення ---------- */
  $("#trackForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const msg = $("#trackMsg");
    const data = new FormData(e.currentTarget);
    msg.className = "form-msg";
    try {
      if (!serverOnline) throw new Error("Щоб перевірити замовлення, запустіть сервер (python app.py)");
      const res = await fetch(`${API}/order-status?id=${encodeURIComponent(data.get("id"))}&phone=${encodeURIComponent(data.get("phone"))}`);
      const out = await res.json();
      if (!res.ok) throw new Error(out.error || "Помилка");
      msg.classList.add("is-ok");
      msg.textContent = `Замовлення №${out.id} на ${money(out.total)}: ${out.status}.`;
    } catch (err) {
      msg.classList.add("is-error");
      msg.textContent = err.message;
    }
  });

  /* ---------- Пошук міста в кошику ---------- */
  (function initCitySearch() {
    const input = $("#cityInput");
    const list = $("#cityList");
    if (!input || !list) return;
    const cities = window.SETPOINT_CITIES || [];
    // Нормалізація: без апострофів і дефісів, рос./укр. літери зводимо до спільних
    const cn = (s) => String(s || "").toLowerCase()
      .replace(/['’ʼ`]/g, "").replace(/[-\s]+/g, " ")
      .replace(/[іїиы]/g, "и").replace(/[еєэё]/g, "е").replace(/ґ/g, "г").trim();
    const index = cities.map((c) => ({ ...c, key: cn(c.name), alt: cn(c.aliases) }));
    const label = (c) => (c.region === "м. Київ" ? c.name : `${c.name}, ${c.region} обл.`);
    let items = [];
    let active = -1;

    function close() {
      list.hidden = true;
      input.setAttribute("aria-expanded", "false");
      active = -1;
    }
    function mark(text, q) {
      const i = cn(text).indexOf(q);
      // позиції в нормалізованому рядку збігаються з оригіналом, якщо немає апострофів/дефісів
      if (i < 0 || /['’ʼ`-]/.test(text)) return esc(text);
      return esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
    }
    function render() {
      const q = cn(input.value);
      if (!q) { close(); return; }
      const starts = index.filter((c) => c.key.startsWith(q));
      const words = index.filter((c) => !c.key.startsWith(q) && c.key.includes(" " + q));
      const old = index.filter((c) => !c.key.startsWith(q) && !c.key.includes(" " + q) && c.alt && c.alt.split(" ").some((w) => w.startsWith(q)));
      items = [...starts, ...words, ...old].slice(0, 8);
      active = items.length ? 0 : -1;
      list.innerHTML = items.length
        ? items.map((c, i) => `<li role="option" id="city-${i}" data-i="${i}" class="${i === active ? "is-active" : ""}">
            <span>${mark(c.name, q)}</span><small>${esc(c.region === "м. Київ" ? "столиця" : c.region + " обл.")}${c.aliases && !c.key.includes(q) ? " · раніше " + esc(c.aliases.split(" ")[0]) : ""}</small>
          </li>`).join("")
        : `<li class="city-empty">Місто не знайдено. Перевірте назву або впишіть свій населений пункт — ми уточнимо доставку.</li>`;
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }
    function highlight() {
      $$("li[data-i]", list).forEach((li) => li.classList.toggle("is-active", Number(li.dataset.i) === active));
      const el = $(`#city-${active}`, list);
      if (el) { el.scrollIntoView({ block: "nearest" }); input.setAttribute("aria-activedescendant", el.id); }
    }
    function choose(i) {
      const c = items[i];
      if (!c) return;
      input.value = label(c);
      close();
      $("[name=branch]", input.form)?.focus();
    }

    input.addEventListener("input", render);
    input.addEventListener("focus", () => { if (input.value && !input.value.includes(",")) render(); });
    input.addEventListener("keydown", (e) => {
      if (list.hidden || !items.length) return;
      if (e.key === "ArrowDown") { e.preventDefault(); active = (active + 1) % items.length; highlight(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); active = (active - 1 + items.length) % items.length; highlight(); }
      else if (e.key === "Enter") { e.preventDefault(); choose(active); }
      else if (e.key === "Escape") { e.stopPropagation(); close(); }
    });
    list.addEventListener("mousedown", (e) => {
      const li = e.target.closest("li[data-i]");
      if (li) { e.preventDefault(); choose(Number(li.dataset.i)); }
    });
    input.addEventListener("blur", () => setTimeout(close, 100));
  })();

  /* ---------- Акаунт: стан користувача ---------- */
  async function apiSend(url, method, body) {
    const res = await fetch(`${API}${url}`, {
      method, headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined, credentials: "same-origin"
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(out.error || "Помилка сервера");
    return out;
  }

  async function loadUser() {
    if (!serverOnline) return;
    try {
      const res = await fetch(`${API}/me`, { credentials: "same-origin" });
      user = (await res.json()).user;
    } catch { user = null; }
  }

  // Підставляє дані користувача в кошик і форму відгуку (лише в порожні поля)
  function fillUserFields() {
    if (!user) return;
    const set = (sel, val) => { const el = $(sel); if (el && !el.value && val) el.value = val; };
    set("#checkout [name=name]", user.name);
    set("#checkout [name=phone]", user.phone);
    set("#checkout [name=email]", user.email);
    set("#reviewForm [name=author]", user.name);
  }

  function updateUserUI() {
    $$("[data-user-link]").forEach((a) => {
      const label = user ? `Особистий кабінет — ${user.name}` : "Увійти або зареєструватися";
      a.setAttribute("aria-label", label);
      a.title = label;
      a.classList.toggle("is-auth", !!user);
      const dot = $(".user-dot", a);
      if (dot) dot.hidden = !user;
    });
    $$("[data-user-name]").forEach((el) => (el.textContent = user ? user.name : ""));
    fillUserFields();
  }

  /* ---------- Сторінка «Особистий кабінет» ---------- */
  function initAccountPage() {
    const authBox = $("#authBox");
    if (!authBox) return;
    const profileBox = $("#profileBox");
    $("#accountLoading").hidden = true;

    const showTab = (name) => {
      $$("[role=tab][data-auth-tab]").forEach((t) => {
        const on = t.dataset.authTab === name;
        t.classList.toggle("is-active", on);
        t.setAttribute("aria-selected", String(on));
      });
      $("#loginForm").hidden = name !== "login";
      $("#registerForm").hidden = name !== "register";
      const first = $(name === "login" ? "#loginForm input" : "#registerForm input");
      if (first && window.innerWidth > 900) first.focus();
    };

    async function showProfile() {
      authBox.hidden = true;
      profileBox.hidden = false;
      updateUserUI();
      const f = $("#profileForm");
      f.name.value = user.name || "";
      f.email.value = user.email || "";
      f.phone.value = user.phone || "";
      const since = new Date(String(user.created_at).replace(" ", "T") + "Z");
      $("#profileSince").textContent = isNaN(since) ? "" :
        `З нами з ${since.toLocaleDateString("uk-UA", { day: "numeric", month: "long", year: "numeric" })}`;
      await renderMyOrders();
    }

    function showAuth() {
      profileBox.hidden = true;
      authBox.hidden = false;
      showTab(location.hash === "#register" ? "register" : "login");
    }

    async function renderMyOrders() {
      const box = $("#myOrders");
      box.innerHTML = `<p class="muted">Завантаження…</p>`;
      try {
        const res = await fetch(`${API}/my-orders`, { credentials: "same-origin" });
        const list = await res.json();
        if (!res.ok) throw new Error(list.error);
        box.innerHTML = list.length ? list.map((o) => {
          const date = new Date(String(o.created_at).replace(" ", "T") + "Z");
          return `<article class="order-card">
            <div class="order-card__head">
              <div><strong>Замовлення №${o.id}</strong>
                <span>${isNaN(date) ? "" : date.toLocaleDateString("uk-UA", { day: "numeric", month: "long", year: "numeric" })}</span></div>
              <span class="order-status order-status--${esc(o.status)}">${esc(o.status_text)}</span>
            </div>
            <ul class="order-card__items">${o.items.map((i) => `
              <li>${mediaHTML(i.image, i.name, "media--contain")}
                <a href="product.html?id=${i.id}">${esc(i.name)}</a>
                <span>${i.quantity} × ${money(i.unit_price)}</span></li>`).join("")}
            </ul>
            <div class="order-card__foot">
              <span>${esc(o.np_city || "")}${o.np_branch ? ", Нова пошта " + esc(o.np_branch) : ""}</span>
              <strong>${o.discount ? `<small class="order-card__discount">−${money(o.discount)} · ${esc(o.promo_code || "")}</small>` : ""}${money(o.total)}</strong>
            </div>
          </article>`;
        }).join("") : `<div class="orders-empty">
            <p>У вас ще немає замовлень. Замовлення, оформлені після входу в акаунт, з'являться тут.</p>
            <a class="btn btn--accent" href="catalog.html">До каталогу <span class="arrow">↗</span></a>
          </div>`;
      } catch (err) {
        box.innerHTML = `<p class="form-msg is-error">${esc(err.message || "Не вдалося завантажити замовлення")}</p>`;
      }
    }

    // Перемикання вкладок «Вхід» / «Реєстрація»
    $$("[data-auth-tab]").forEach((b) => b.addEventListener("click", () => {
      showTab(b.dataset.authTab);
      history.replaceState(null, "", b.dataset.authTab === "register" ? "#register" : "#login");
    }));

    // Показати / сховати пароль
    $$("[data-pw-toggle]").forEach((b) => b.addEventListener("click", () => {
      const input = b.previousElementSibling;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      b.classList.toggle("is-visible", show); // око ↔ перекреслене око
      b.setAttribute("aria-pressed", String(show));
      b.setAttribute("aria-label", show ? "Сховати пароль" : "Показати пароль");
      b.title = show ? "Сховати пароль" : "Показати пароль";
      input.focus();
    }));

    function bindAuthForm(form, url, check) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const msg = $(".form-msg", form);
        const btn = $("button[type=submit]", form);
        const data = Object.fromEntries(new FormData(form));
        msg.className = "form-msg";
        const problem = check(data);
        if (problem) { msg.classList.add("is-error"); msg.textContent = problem; return; }
        btn.disabled = true;
        msg.textContent = "Зачекайте…";
        try {
          const out = await apiSend(url, "POST", data);
          user = out.user;
          form.reset();
          msg.textContent = "";
          const next = new URLSearchParams(location.search).get("next");
          if (next && /^[a-z]+\.html/.test(next)) { location.href = next; return; }
          await showProfile();
          window.scrollTo({ top: 0, behavior: "smooth" });
        } catch (err) {
          msg.classList.add("is-error");
          msg.textContent = err.message;
        } finally {
          btn.disabled = false;
        }
      });
    }

    const emailOk = (v) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(String(v || "").trim());
    bindAuthForm($("#loginForm"), "/login", (d) =>
      !emailOk(d.email) ? "Введіть коректний e-mail" : !d.password ? "Введіть пароль" : "");
    bindAuthForm($("#registerForm"), "/register", (d) =>
      (d.name || "").trim().length < 2 ? "Вкажіть ім'я" :
      !emailOk(d.email) ? "Введіть коректний e-mail" :
      (d.password || "").length < 8 ? "Пароль має містити щонайменше 8 символів" : "");

    $("#logoutBtn").addEventListener("click", async () => {
      try { await apiSend("/logout", "POST"); } catch {}
      user = null;
      updateUserUI();
      showAuth();
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    $("#profileForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.currentTarget;
      const msg = $(".form-msg", f);
      msg.className = "form-msg";
      try {
        const out = await apiSend("/me", "PATCH", { name: f.name.value, phone: f.phone.value });
        user = out.user;
        updateUserUI();
        msg.classList.add("is-ok");
        msg.textContent = "Збережено ✓";
      } catch (err) {
        msg.classList.add("is-error");
        msg.textContent = err.message;
      }
    });

    if (!serverOnline) {
      showAuth();
      $("#authOffline").hidden = false;
      $$("#authBox form button[type=submit]").forEach((b) => (b.disabled = true));
      return;
    }
    user ? showProfile() : showAuth();
  }

  /* ---------- Старт ---------- */
  async function load() {
    try {
      if (location.protocol === "file:") throw new Error("offline");
      const res = await fetch(`${API}/products`);
      if (!res.ok) throw new Error("bad");
      products = await res.json();
      serverOnline = true;
    } catch {
      products = window.SETPOINT_PRODUCTS || [];
    }
    await loadUser();
    if (state.q) state.category = "all";
    initCatalog();
    $$("[data-products]").forEach(renderGrid);
    initProductPage();
    renderCart();
    updateUserUI();
    initAccountPage();
  }
  load();
})();
