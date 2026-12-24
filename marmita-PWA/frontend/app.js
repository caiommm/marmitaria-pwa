const API_BASE = "http://127.0.0.1:8000";

let menuData = null;
let cart = [];
let activeDish = null;

const els = {
  baseText: document.getElementById("base-text"),
  badge: document.getElementById("status-badge"),
  closedBanner: document.getElementById("closed-banner"),
  executivoList: document.getElementById("executivo-list"),
  especialList: document.getElementById("especial-list"),
  cartItems: document.getElementById("cart-items"),
  checkoutForm: document.getElementById("checkout-form"),
  addressFields: document.getElementById("address-fields"),
  paymentMethod: document.getElementById("payment-method"),
  subtotalVal: document.getElementById("subtotal-val"),
  voucherVal: document.getElementById("voucher-val"),
  totalVal: document.getElementById("total-val"),
  formError: document.getElementById("form-error"),
  submitBtn: document.getElementById("submit-order-btn"),
  modal: document.getElementById("dish-modal"),
  modalForm: document.getElementById("modal-form"),
  modalTitle: document.getElementById("modal-title"),
  modalQty: document.getElementById("modal-qty"),
  sidesLegend: document.getElementById("sides-legend"),
  sidesOptions: document.getElementById("sides-options"),
  modalError: document.getElementById("modal-error"),
  cancelModalBtn: document.getElementById("cancel-modal-btn"),
};

const fmtBRL = (v) =>
  new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(v || 0);

function getSelectedSize() {
  return document.querySelector('input[name="size"]:checked')?.value || "P";
}

function getSelectedMode() {
  return document.querySelector('input[name="mode"]:checked')?.value || "delivery";
}

async function loadMenu() {
  const res = await fetch(`${API_BASE}/api/menu`);
  menuData = await res.json();

  els.baseText.textContent = `Inclui: ${menuData.base_included_text}`;
  if (menuData.is_open) {
    els.badge.textContent = `Aberto (${menuData.open_hour}–${menuData.close_hour})`;
    els.badge.classList.remove("closed");
    els.closedBanner.classList.add("hidden");
    els.submitBtn.disabled = false;
  } else {
    els.badge.textContent = "Cozinha fechada";
    els.badge.classList.add("closed");
    els.closedBanner.textContent = `Cozinha fechada. Pedidos apenas entre ${menuData.open_hour} e ${menuData.close_hour}.`;
    els.closedBanner.classList.remove("hidden");
    els.submitBtn.disabled = true;
  }

  renderDishes();
  renderTotals();
}

function renderDishes() {
  const makeCard = (dish) => {
    const card = document.createElement("article");
    card.className = "dish-card";
    card.innerHTML = `
      <h3>${dish.name}</h3>
      <div class="prices">P: ${fmtBRL(dish.price_p)} · G: ${fmtBRL(dish.price_g)}</div>
      <button type="button" class="btn primary" ${!menuData.is_open ? "disabled" : ""}>Montar</button>
    `;
    card.querySelector("button").addEventListener("click", () => openDishModal(dish));
    return card;
  };

  els.executivoList.innerHTML = "";
  els.especialList.innerHTML = "";

  for (const dish of menuData.dishes) {
    if (dish.category === "executivo") {
      els.executivoList.appendChild(makeCard(dish));
    } else {
      els.especialList.appendChild(makeCard(dish));
    }
  }
}

function renderSidesOptions() {
  const size = getSelectedSize();
  els.sidesLegend.textContent =
    size === "P"
      ? "Acompanhamentos (P: até 1)"
      : "Acompanhamentos (G: até 2, obrigatoriamente diferentes)";

  els.sidesOptions.innerHTML = "";
  for (const side of menuData.sides) {
    const label = document.createElement("label");
    label.className = "checkbox-row";
    label.innerHTML = `<input type="checkbox" value="${side.name}" /> ${side.name}`;
    els.sidesOptions.appendChild(label);
  }
}

function openDishModal(dish) {
  activeDish = dish;
  els.modalTitle.textContent = `${dish.name}`;
  els.modalQty.value = "1";
  document.querySelector('input[name="size"][value="P"]').checked = true;
  els.modalError.classList.add("hidden");
  renderSidesOptions();
  els.modal.showModal();
}

document.querySelectorAll('input[name="size"]').forEach((r) => {
  r.addEventListener("change", () => {
    els.modalError.classList.add("hidden");
    renderSidesOptions();
  });
});

els.cancelModalBtn.addEventListener("click", () => els.modal.close());

els.modalForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const size = getSelectedSize();
  const qty = Number(els.modalQty.value || 1);
  const selectedSides = [...els.sidesOptions.querySelectorAll('input[type="checkbox"]:checked')].map(
    (cb) => cb.value
  );

  if (size === "P" && selectedSides.length > 1) {
    els.modalError.textContent = "Marmita P permite no máximo 1 acompanhamento.";
    els.modalError.classList.remove("hidden");
    return;
  }

  if (size === "G") {
    if (selectedSides.length > 2) {
      els.modalError.textContent = "Marmita G permite no máximo 2 acompanhamentos.";
      els.modalError.classList.remove("hidden");
      return;
    }
    const unique = new Set(selectedSides.map((s) => s.toLowerCase()));
    if (unique.size !== selectedSides.length) {
      els.modalError.textContent = "Na marmita G, os acompanhamentos devem ser diferentes.";
      els.modalError.classList.remove("hidden");
      return;
    }
  }

  const unitPrice = size === "P" ? activeDish.price_p : activeDish.price_g;
  cart.push({
    dish_id: activeDish.id,
    dish_name: activeDish.name,
    size,
    quantity: qty,
    sides: selectedSides,
    unit_price: unitPrice,
    line_total: Number((unitPrice * qty).toFixed(2)),
  });

  els.modal.close();
  renderCart();
});

function renderCart() {
  els.cartItems.innerHTML = "";
  if (cart.length === 0) {
    els.cartItems.innerHTML = '<p class="muted">O carrinho está vazio.</p>';
    renderTotals();
    return;
  }

  cart.forEach((item, idx) => {
    const row = document.createElement("div");
    row.className = "cart-row";
    const sidesTxt = item.sides.length ? item.sides.join(", ") : "Sem extra";
    row.innerHTML = `
      <div>
        <strong>${item.quantity}x ${item.dish_name} (${item.size})</strong>
        <div class="muted">Acomp.: ${sidesTxt} · ${fmtBRL(item.line_total)}</div>
      </div>
      <button type="button" class="btn">Remover</button>
    `;
    row.querySelector("button").addEventListener("click", () => {
      cart.splice(idx, 1);
      renderCart();
    });
    els.cartItems.appendChild(row);
  });

  renderTotals();
}

function calcTotals() {
  const subtotal = cart.reduce((acc, i) => acc + i.line_total, 0);
  let voucherFee = 0;
  if (els.paymentMethod.value === "voucher" && menuData) {
    const val = Number(menuData.voucher_fee_value || 0);
    voucherFee =
      menuData.voucher_fee_type === "percent"
        ? Number((subtotal * (val / 100)).toFixed(2))
        : Number(val.toFixed(2));
  }
  return { subtotal, voucherFee, total: Number((subtotal + voucherFee).toFixed(2)) };
}

function renderTotals() {
  const { subtotal, voucherFee, total } = calcTotals();
  els.subtotalVal.textContent = fmtBRL(subtotal);
  els.voucherVal.textContent = fmtBRL(voucherFee);
  els.totalVal.textContent = fmtBRL(total);
}

document.querySelectorAll('input[name="mode"]').forEach((r) => {
  r.addEventListener("change", () => {
    els.addressFields.classList.toggle("hidden", getSelectedMode() !== "delivery");
  });
});

els.paymentMethod.addEventListener("change", renderTotals);

function buildWhatsAppMessage(orderId, payload, totals) {
  const lines = [
    `*Pedido #${orderId}*`,
    `Cliente: ${payload.customer_name} (${payload.customer_phone})`,
    `Modalidade: ${payload.mode === "delivery" ? "Entrega" : "Comer na loja / Retirar"}`,
  ];

  if (payload.mode === "delivery" && payload.address) {
    lines.push(
      `Endereço: ${payload.address.street}, ${payload.address.number} - ${payload.address.neighborhood}` +
        (payload.address.complement ? ` (${payload.address.complement})` : "")
    );
  }

  lines.push(`Talher: ${payload.needs_cutlery ? "Sim" : "Não"}`);
  lines.push(`Pagamento: ${payload.payment_method.toUpperCase()}`);
  lines.push("", "*Itens:*");

  for (const item of cart) {
    const sides = item.sides.length ? ` | Acomp.: ${item.sides.join(" + ")}` : "";
    lines.push(`- ${item.quantity}x ${item.dish_name} (${item.size})${sides} — ${fmtBRL(item.line_total)}`);
  }

  if (totals.voucherFee > 0) {
    lines.push(`Acréscimo voucher: ${fmtBRL(totals.voucherFee)}`);
  }
  lines.push(`*Total: ${fmtBRL(totals.total)}*`);

  return encodeURIComponent(lines.join("\n"));
}

els.checkoutForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.formError.classList.add("hidden");

  if (cart.length === 0) {
    els.formError.textContent = "Adicione pelo menos uma marmita ao carrinho.";
    els.formError.classList.remove("hidden");
    return;
  }

  const mode = getSelectedMode();
  const address =
    mode === "delivery"
      ? {
          street: document.getElementById("addr-street").value.trim(),
          number: document.getElementById("addr-number").value.trim(),
          neighborhood: document.getElementById("addr-neighborhood").value.trim(),
          complement: document.getElementById("addr-complement").value.trim(),
        }
      : null;

  const payload = {
    customer_name: document.getElementById("customer-name").value.trim(),
    customer_phone: document.getElementById("customer-phone").value.trim(),
    mode,
    address,
    needs_cutlery: document.getElementById("needs-cutlery").checked,
    payment_method: els.paymentMethod.value,
    items: cart.map((i) => ({
      dish_id: i.dish_id,
      size: i.size,
      quantity: i.quantity,
      sides: i.sides,
    })),
  };

  const res = await fetch(`${API_BASE}/api/orders`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });

  const data = await res.json();
  if (!res.ok) {
    els.formError.textContent = data.detail || "Não foi possível concluir o pedido.";
    els.formError.classList.remove("hidden");
    return;
  }

  const totals = calcTotals();
  const msg = buildWhatsAppMessage(data.order_id, payload, totals);
  const phone = (data.whatsapp_phone || "").replace(/\D/g, "");
  const waUrl = `https://wa.me/${phone}?text=${msg}`;

  cart = [];
  renderCart();
  els.checkoutForm.reset();
  els.addressFields.classList.remove("hidden");

  window.open(waUrl, "_blank", "noopener,noreferrer");
});

renderCart();
loadMenu();