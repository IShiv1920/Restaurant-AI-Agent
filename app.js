const state = {
  currentOrderId: null,
  currentOrder: null,
};

const lookupPanel = document.querySelector("#lookupPanel");
const lookupForm = document.querySelector("#lookupForm");
const lookupInput = document.querySelector("#lookupInput");
const orderCard = document.querySelector("#orderCard");
const orderTitle = document.querySelector("#orderTitle");
const platformChip = document.querySelector("#platformChip");
const etaText = document.querySelector("#etaText");
const statusText = document.querySelector("#statusText");
const timeline = document.querySelector("#timeline");
const itemsText = document.querySelector("#itemsText");
const partnerText = document.querySelector("#partnerText");
const chatLog = document.querySelector("#chatLog");
const chatForm = document.querySelector("#chatForm");
const messageInput = document.querySelector("#messageInput");
const heroEta = document.querySelector("#heroEta");
const heroStatus = document.querySelector("#heroStatus");
const issueOptions = document.querySelector("#issueOptions");

const statusSteps = [
  "received",
  "confirmed",
  "preparing",
  "ready",
  "out_for_delivery",
  "delivered",
];

const issueOptionData = [
  {
    label: "Packaging or spillage issue",
    message: "I have packaging or spillage issue with my order",
  },
  {
    label: "Missing or incorrect items",
    message: "Items are missing or incorrect in my order",
  },
  {
    label: "Taste, quality, or quantity issue",
    message: "I have food taste, quality, or quantity issue with my order",
  },
  {
    label: "Order not received",
    message: "I have not received my order",
  },
];

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return response.json();
}

async function askAgent(message, visible = true) {
  if (visible) {
    addMessage("customer", message);
  }

  const localResult = answerLocally(message);
  if (localResult) {
    addMessage("agent", localResult.text);
    renderIssueOptions(localResult.options || []);
    return localResult;
  }

  const result = await api("/api/chat", {
    method: "POST",
    body: JSON.stringify({
      message,
      current_order_id: state.currentOrderId,
    }),
  });

  if (result.order) {
    state.currentOrder = result.order;
    state.currentOrderId = result.order.order_id;
    renderOrder(result.order);
  }

  const improvedResult = improveWeakServerReply(message, result);
  addMessage("agent", improvedResult.text);
  renderIssueOptions(improvedResult.options || []);
  return improvedResult;
}

function renderOrder(order) {
  lookupPanel.classList.add("collapsed");
  orderCard.classList.remove("hidden");

  orderTitle.textContent = order.order_id;
  platformChip.textContent = order.platform;
  etaText.textContent = Number(order.eta_minutes) > 0 ? `${order.eta_minutes} min` : "Done";
  statusText.textContent = formatStatus(order.status);
  heroEta.textContent = Number(order.eta_minutes) > 0 ? `${order.eta_minutes}m` : "Done";
  heroStatus.textContent = formatStatus(order.status);
  itemsText.textContent = order.items.join(", ");
  partnerText.textContent = order.delivery_partner
    ? `Delivery partner: ${order.delivery_partner}`
    : "Delivery partner will be assigned soon";

  renderTimeline(order.status);
}

function renderTimeline(status) {
  const activeIndex = status === "delayed"
    ? statusSteps.indexOf("out_for_delivery")
    : statusSteps.indexOf(status);

  timeline.innerHTML = statusSteps.map((step, index) => {
    const stateClass = index <= activeIndex ? "done" : "";
    const label = formatStatus(step);
    return `<li class="${stateClass}"><span></span>${escapeHtml(label)}</li>`;
  }).join("");

  if (status === "delayed") {
    timeline.insertAdjacentHTML(
      "beforeend",
      '<li class="warning"><span></span>Delayed, support is watching</li>'
    );
  }
}

function addMessage(role, text) {
  const message = document.createElement("div");
  message.className = `message ${role}`;
  message.textContent = text;
  chatLog.appendChild(message);
  chatLog.scrollTop = chatLog.scrollHeight;
}

function renderIssueOptions(options) {
  if (!options.length) {
    issueOptions.classList.add("hidden");
    issueOptions.innerHTML = "";
    return;
  }

  issueOptions.classList.remove("hidden");
  issueOptions.innerHTML = options.map((option) => `
    <button data-message="${escapeHtml(option.message)}">
      ${escapeHtml(option.label)}
    </button>
  `).join("");

  issueOptions.querySelectorAll("button").forEach((button) => {
    button.addEventListener("click", () => {
      messageInput.value = button.dataset.message;
      chatForm.requestSubmit();
    });
  });
}

function answerLocally(message) {
  const text = normalize(message);

  if (isRefundRequest(text)) {
    return {
      text: refundReply(),
      intent: "refund",
      order: state.currentOrder,
      options: issueOptionData,
    };
  }

  if (isPackagingIssue(text)) {
    return {
      text: withOrder(
        "I am sorry about the packaging or spillage issue. Please keep photos of the package and spilled item ready. I have logged this for support review.",
        "I can help with packaging or spillage. Please track your order first, then choose this issue again."
      ),
      intent: "packaging_issue",
      order: state.currentOrder,
      options: [],
    };
  }

  if (isMissingIssue(text)) {
    const items = state.currentOrder ? state.currentOrder.items.join(", ") : "";
    return {
      text: withOrder(
        `I have logged a missing/incorrect item issue. Your recorded items are: ${items}. Please tell me which item is missing or incorrect.`,
        "I can help with missing or incorrect items. Please track your order first, then choose this issue again."
      ),
      intent: "missing_items",
      order: state.currentOrder,
      options: [],
    };
  }

  if (isQualityIssue(text)) {
    return {
      text: withOrder(
        "I am sorry the food was not right. I have logged a taste, quality, or quantity complaint. Please share what went wrong so support can review it properly.",
        "I can help with taste, quality, or quantity issues. Please track your order first, then choose this issue again."
      ),
      intent: "quality_issue",
      order: state.currentOrder,
      options: [],
    };
  }

  if (isNotReceivedIssue(text)) {
    return {
      text: notReceivedReply(),
      intent: "not_received",
      order: state.currentOrder,
      options: [],
    };
  }

  if (isHelpRequest(text)) {
    return {
      text: "Sure. What kind of issue are you facing with your order?",
      intent: "issue_menu",
      order: state.currentOrder,
      options: issueOptionData,
    };
  }

  return null;
}

function improveWeakServerReply(message, result) {
  const text = normalize(message);

  if (isRefundRequest(text)) {
    return {
      ...result,
      text: refundReply(),
      intent: "refund",
      options: issueOptionData,
    };
  }

  if (isHelpRequest(text) || result.intent === "off_topic") {
    return {
      ...result,
      text: isHelpRequest(text)
        ? "Sure. What kind of issue are you facing with your order?"
        : "I am your food-order assistant. I can guide you with tracking, refund, delivery, or order issues. Choose an option below.",
      intent: isHelpRequest(text) ? "issue_menu" : "guided_fallback",
      options: isHelpRequest(text) ? issueOptionData : [
        { label: "Track my order", message: "Where is my order?" },
        { label: "Order issues", message: "I need help with my order" },
        { label: "Refund support", message: "I want refund" },
      ],
    };
  }

  return result;
}

function refundReply() {
  if (!state.currentOrder) {
    return "I can help with refund support. Please track your order first, then choose the reason below.";
  }

  const order = state.currentOrder;
  if (["received", "confirmed", "preparing"].includes(order.status)) {
    return `I can help with a refund request for ${order.order_id}. Since your order is still active, the restaurant should first confirm cancellation. Choose the issue reason below so support can review it correctly.`;
  }
  if (["ready", "out_for_delivery", "delayed"].includes(order.status)) {
    return `Your order ${order.order_id} is already in progress, so an instant refund may not be possible. Choose the issue reason below and I will log it for support review.`;
  }
  if (order.status === "delivered") {
    return `I can help with a refund review for ${order.order_id}. Choose the reason below, and support may ask for photos or delivery proof.`;
  }
  return `I can help with refund support for ${order.order_id}. Choose the issue reason below.`;
}

function notReceivedReply() {
  if (!state.currentOrder) {
    return "I can check that. Please track your order first using order ID or phone number.";
  }

  const order = state.currentOrder;
  if (order.status === "delivered") {
    return `${order.order_id} is marked as delivered, but I have logged that you did not receive it. Support should verify delivery proof and partner details.`;
  }
  if (["out_for_delivery", "delayed"].includes(order.status)) {
    return `Your order ${order.order_id} is still on the way. Current ETA is about ${order.eta_minutes} minutes. I have also logged your not-received concern.`;
  }
  return `Your order ${order.order_id} is currently ${formatStatus(order.status)}. It has not reached the delivery stage yet, but I have logged your concern for support.`;
}

function withOrder(knownOrderReply, missingOrderReply) {
  return state.currentOrder ? knownOrderReply : missingOrderReply;
}

function normalize(value) {
  return String(value).toLowerCase().replace(/[^a-z0-9\s]/g, " ").replace(/\s+/g, " ").trim();
}

function isHelpRequest(text) {
  return ["help", "support", "issue", "problem", "complaint", "order issue"].some((word) => text.includes(word));
}

function isRefundRequest(text) {
  return ["refund", "money back", "return money", "amount back"].some((word) => text.includes(word));
}

function isPackagingIssue(text) {
  return ["packaging", "package", "packing", "spillage", "spill", "spilled", "leak", "leaked"].some((word) => text.includes(word));
}

function isMissingIssue(text) {
  return ["missing", "incorrect", "wrong item", "wrong food", "not in order"].some((word) => text.includes(word));
}

function isQualityIssue(text) {
  return ["taste", "quality", "quantity", "stale", "less", "bad", "cold", "burnt"].some((word) => text.includes(word));
}

function isNotReceivedIssue(text) {
  return ["not received", "not recived", "not recieved", "did not receive", "have not received", "never arrived"].some((word) => text.includes(word));
}

function formatStatus(status) {
  return status.replaceAll("_", " ");
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

lookupForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const lookupValue = lookupInput.value.trim();
  if (!lookupValue) return;

  try {
    await askAgent(`Track my order ${lookupValue}`);
    lookupInput.value = "";
  } catch (error) {
    addMessage("agent", "I could not reach the order system right now.");
  }
});

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = messageInput.value.trim();
  if (!text) return;

  try {
    await askAgent(text);
    messageInput.value = "";
  } catch (error) {
    addMessage("agent", "I could not reach the order system right now.");
  }
});

document.querySelectorAll("[data-example]").forEach((button) => {
  button.addEventListener("click", () => {
    lookupInput.value = button.dataset.example;
    lookupForm.requestSubmit();
  });
});

document.querySelectorAll("[data-message]").forEach((button) => {
  button.addEventListener("click", () => {
    messageInput.value = button.dataset.message;
    chatForm.requestSubmit();
  });
});

addMessage("agent", "Hi! I can track your food order. Enter your order ID or phone number above.");
