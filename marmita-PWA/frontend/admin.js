const API_BASE = "http://127.0.0.1:8000";
let token = sessionStorage.getItem("marmitaria_token") || "";

const STATUS_LABELS = {
  received: "Recebido",
  preparing: "Em preparo",
  out_for_delivery: "Saiu p/ entrega",
  ready: "Pronto",
  completed: "Concluído",
  cancelled: "Cancelado",
};

const fmtBRL = (v) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(v || 0);

const els = {
  sessionInfo: document.getElementById("session-info"),
  logoutBtn: document.getElementById("logout-btn"),
  loginCard: document.getElementById("login-card"),
  loginForm: document.getElementById("login-form"),
  loginError: document.getElementById("login-error"),
  panelContent: document.getElementById("panel-content"),
  ordersDate: document.getElementById("orders-date"),
  refreshOrdersBtn: document.getElementById("refresh-orders-btn"),
  cashKpis: document.getElementById("cash-kpis"),
  ordersList: document.getElementById("orders-list"),
  dishForm: document.getElementById("dish-form"),
  dishesList: document.getElementById("dishes-list"),
  sideForm: document.getElementById("side-form"),
  sidesList: document.getElementById("sides-list"),
  settingsForm: document.getElementById("settings-form"),
  settingsMsg: document.getElementById("settings-msg"),
  customersSearch: document.getElementById("customers-search"),
  refreshCustomersBtn: document.getElementById("refresh-customers-btn"),
  customersList: document.getElementById("customers-list"),
};

async function api(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
  });
  if (res.status === 401) {
    logout();
    throw new Error("Sessão expirada.");
  }
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || "Erro na requisição.");
  return data;
}

function logout() {
  token = "";
  sessionStorage.removeItem("marmitaria_token");
  sessionStorage.removeItem("marmitaria_user");
  els.sessionInfo.textContent = "Não autenticado";
  els.logoutBtn.classList.add("hidden");
  els.loginCard.classList.remove("hidden");
  els.panelContent.classList.add("hidden");
}

els.logoutBtn.addEventListener("click", logout);

els.loginForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.loginError.classList.add("hidden");
  try {
    const data = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({
        username: document.getElementById("login-user").value.trim(),
        password: document.getElementById("login-pass").value,
      }),
    });
    token = data.token;
    sessionStorage.setItem("marmitaria_token", token);
    sessionStorage.setItem("marmitaria_user", `${data.username} (${data.role})`);
    await Promise.all([loadOrders(), loadCustomers(), loadDishes(), loadSides(), loadSettings()]);
  } catch (err) {
    els.loginError.textContent = err.message;
    els.loginError.classList.remove("hidden");
  }
});

async function enterPanel() {
  els.sessionInfo.textContent = `Logado: ${sessionStorage.getItem("marmitaria_user") || "admin"}`;
  els.logoutBtn.classList.remove("hidden");
  els.loginCard.classList.add("hidden");
  els.panelContent.classList.remove("hidden");
  if (!els.ordersDate.value) {
    els.ordersDate.value = new Date().toISOString().slice(0, 10);
  }
  await Promise.all([loadOrders(), loadDishes(), loadSides(), loadSettings()]);
}

async function loadCustomers() {
  const q = els.customersSearch.value.trim();
  const data = await api(`/api/admin/customers?q=${encodeURIComponent(q)}`);
  els.customersList.innerHTML = "";

  if (!data.customers.length) {
    els.customersList.innerHTML = '<p class="muted">Nenhum cliente encontrado.</p>';
    return;
  }

  for (const c of data.customers) {
    const row = document.createElement("div");
    row.className = "item-row";
    const modeLabel = c.last_mode === "delivery" ? "Entrega" : "Comer na loja / Retirar";
    row.innerHTML = `
      <div>
        <strong>${c.customer_name}</strong> · <span class="cart-meta">${c.customer_phone}</span>
        <div class="cart-meta">Último pedido: ${c.last_order_at.replace("T", " ")} · ${modeLabel}</div>
        <div class="cart-meta">Endereço: ${c.last_address}</div>
      </div>
      <div class="actions-inline">
        <span class="chip">Pedidos <strong>${c.orders_count}</strong></span>
        <span class="chip">Total <strong>${fmtBRL(c.total_spent)}</strong></span>
      </div>
    `;
    els.customersList.appendChild(row);
  }
}

els.refreshCustomersBtn.addEventListener("click", loadCustomers);
els.customersSearch.addEventListener("input", () => {
  clearTimeout(window.__custTimer);
  window.__custTimer = setTimeout(loadCustomers, 250);
});

async function loadOrders() {
  const date = els.ordersDate.value;
  const data = await api(`/api/admin/orders?date=${encodeURIComponent(date)}`);
  const pay = data.totals_by_payment || {};

  els.cashKpis.innerHTML = `
    <div class="kpi"><span>Pedidos</span><strong>${data.orders_count}</strong></div>
    <div class="kpi"><span>Bruto (sem cancelados)</span><strong>${fmtBRL(data.gross_total)}</strong></div>
    <div class="kpi"><span>Taxas voucher</span><strong>${fmtBRL(data.voucher_fees_total)}</strong></div>
    <div class="kpi"><span>Pix</span><strong>${fmtBRL(pay.pix)}</strong></div>
    <div class="kpi"><span>Débito</span><strong>${fmtBRL(pay.debit)}</strong></div>
    <div class="kpi"><span>Crédito</span><strong>${fmtBRL(pay.credit)}</strong></div>
    <div class="kpi"><span>Voucher</span><strong>${fmtBRL(pay.voucher)}</strong></div>
  `;

  els.ordersList.innerHTML = "";
  if (!data.orders.length) {
    els.ordersList.innerHTML = '<p class="muted">Sem pedidos nesta data.</p>';
    return;
  }

  for (const ord of data.orders) {
    const row = document.createElement("div");
    row.className = "item-row";
    const itemsTxt = ord.items
      .map((i) => `${i.quantity}x ${i.dish_name} (${i.size})${i.sides.length ? ` [${i.sides.join("+")}]` : ""}`)
      .join(" · ");
    const addrTxt =
      ord.mode === "delivery"
        ? `Entrega: ${ord.address_street}, ${ord.address_number} - ${ord.address_neighborhood}`
        : "Comer na loja / Retirar";

    const select = document.createElement("select");
    for (const [val, label] of Object.entries(STATUS_LABELS)) {
      const opt = document.createElement("option");
      opt.value = val;
      opt.textContent = label;
      if (ord.status === val) opt.selected = true;
      select.appendChild(opt);
    }
    select.addEventListener("change", async () => {
      await api(`/api/admin/orders/${ord.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({ status: select.value }),
      });
      await loadOrders();
    });

    row.innerHTML = `
      <div>
        <strong>#${ord.id} · ${ord.customer_name}</strong> (${ord.payment_method.toUpperCase()} · ${fmtBRL(ord.total)})
        <div class="cart-meta">${itemsTxt}</div>
        <div class="cart-meta">${addrTxt} · Talher: ${ord.needs_cutlery ? "Sim" : "Não"}</div>
      </div>
    `;
    const wrap = document.createElement("div");
    wrap.className = "actions-inline";
    wrap.appendChild(select);
    row.appendChild(wrap);
    els.ordersList.appendChild(row);
  }
}

els.refreshOrdersBtn.addEventListener("click", loadOrders);
els.ordersDate.addEventListener("change", loadOrders);

async function loadDishes() {
  const dishes = await api("/api/admin/dishes");
  els.dishesList.innerHTML = "";
  for (const d of dishes) {
    const row = document.createElement("div");
    row.className = "item-row";
    row.innerHTML = `
      <div>
        <strong>${d.name}</strong> <span class="cart-meta">(${d.category})</span>
        <div class="cart-meta">P: ${fmtBRL(d.price_p)} · G: ${fmtBRL(d.price_g)}</div>
      </div>
    `;
    const actions = document.createElement("div");
    actions.className = "actions-inline";

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "btn sm";
    toggle.textContent = d.active ? "Ativo (Pausar)" : "Pausado (Ativar)";
    toggle.addEventListener("click", async () => {
      await api(`/api/admin/dishes/${d.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !d.active }),
      });
      await loadDishes();
    });

    actions.appendChild(toggle);
    row.appendChild(actions);
    els.dishesList.appendChild(row);
  }
}

els.dishForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/admin/dishes", {
    method: "POST",
    body: JSON.stringify({
      name: document.getElementById("dish-name").value.trim(),
      category: document.getElementById("dish-category").value,
      price_p: Number(document.getElementById("dish-price-p").value),
      price_g: Number(document.getElementById("dish-price-g").value),
      active: true,
    }),
  });
  els.dishForm.reset();
  await loadDishes();
});

async function loadSides() {
  const sides = await api("/api/admin/sides");
  els.sidesList.innerHTML = "";
  for (const s of sides) {
    const row = document.createElement("div");
    row.className = "item-row";
    row.innerHTML = `<strong>${s.name}</strong>`;
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "btn sm";
    toggle.textContent = s.active ? "Ativo (Pausar)" : "Pausado (Ativar)";
    toggle.addEventListener("click", async () => {
      await api(`/api/admin/sides/${s.id}`, {
        method: "PATCH",
        body: JSON.stringify({ active: !s.active }),
      });
      await loadSides();
    });
    row.appendChild(toggle);
    els.sidesList.appendChild(row);
  }
}

els.sideForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/admin/sides", {
    method: "POST",
    body: JSON.stringify({ name: document.getElementById("side-name").value.trim(), active: true }),
  });
  els.sideForm.reset();
  await loadSides();
});

async function loadSettings() {
  const s = await api("/api/admin/settings");
  document.getElementById("cfg-phone").value = s.whatsapp_phone || "";
  document.getElementById("cfg-open").value = s.open_hour || "09:00";
  document.getElementById("cfg-close").value = s.close_hour || "15:00";
  document.getElementById("cfg-voucher-type").value = s.voucher_fee_type || "fixed";
  document.getElementById("cfg-voucher-val").value = s.voucher_fee_value ?? "0";
  document.getElementById("cfg-enforce").checked = s.enforce_hours === "1";
}

els.settingsForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.settingsMsg.textContent = "";
  await api("/api/admin/settings", {
    method: "PUT",
    body: JSON.stringify({
      whatsapp_phone: document.getElementById("cfg-phone").value.trim(),
      open_hour: document.getElementById("cfg-open").value,
      close_hour: document.getElementById("cfg-close").value,
      voucher_fee_type: document.getElementById("cfg-voucher-type").value,
      voucher_fee_value: Number(document.getElementById("cfg-voucher-val").value || 0),
      enforce_hours: document.getElementById("cfg-enforce").checked,
    }),
  });
  els.settingsMsg.textContent = "Configurações salvas.";
});

if (token) {
  enterPanel().catch(logout);
}