(function () {
  "use strict";

  const api = window.CampusBiteApi;
  const roleNames = {
    customer: "Customer",
    restaurant_owner: "Restaurant owner",
    courier: "Delivery partner",
    admin: "Administrator"
  };
  const cart = new Map();
  let cartRestaurantId = null;
  let selectedRestaurantId = null;

  function make(tag, className, value) {
    const node = document.createElement(tag);
    if (className) {
      node.className = className;
    }
    if (value !== undefined && value !== null) {
      node.textContent = String(value);
    }
    return node;
  }

  function button(label, handler, className) {
    const node = make("button", className || "button button-small", label);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
  }

  function addAlert(parent, message, kind) {
    const alert = make("p", "inline-message " + (kind || "info"), message);
    alert.setAttribute("role", kind === "error" ? "alert" : "status");
    parent.append(alert);
    return alert;
  }

  function setGlobalStatus(message, kind) {
    const status = document.querySelector("#global-status");
    if (!status) {
      return;
    }
    status.textContent = message || "";
    status.className = "global-status" + (kind ? " " + kind : "");
  }

  function setFormFeedback(form, message, kind) {
    const feedback = form.querySelector("[data-form-feedback]");
    if (!feedback) {
      return;
    }
    feedback.textContent = message || "";
    feedback.className = "form-feedback" + (kind ? " " + kind : "");
  }

  function field(labelText, name, type, value, options) {
    const settings = options || {};
    const wrapper = make("label", "field", labelText);
    const input = make(type === "textarea" ? "textarea" : "input");
    input.name = name;
    if (type !== "textarea") {
      input.type = type || "text";
    }
    if (value !== undefined && value !== null) {
      input.value = String(value);
    }
    if (settings.required !== false) {
      input.required = true;
    }
    if (settings.minLength) {
      input.minLength = settings.minLength;
    }
    if (settings.maxLength) {
      input.maxLength = settings.maxLength;
    }
    if (settings.min !== undefined) {
      input.min = String(settings.min);
    }
    if (settings.step !== undefined) {
      input.step = String(settings.step);
    }
    if (settings.placeholder) {
      input.placeholder = settings.placeholder;
    }
    wrapper.append(input);
    return { wrapper, input };
  }

  function selectField(labelText, name, options, selectedValue) {
    const wrapper = make("label", "field", labelText);
    const select = make("select");
    select.name = name;
    options.forEach(function (option) {
      const element = make("option", "", option.label);
      element.value = option.value;
      element.selected = option.value === selectedValue;
      select.append(element);
    });
    wrapper.append(select);
    return { wrapper, input: select };
  }

  function checkboxField(labelText, name, checked) {
    const wrapper = make("label", "checkbox-field");
    const input = make("input");
    input.type = "checkbox";
    input.name = name;
    input.checked = Boolean(checked);
    wrapper.append(input, document.createTextNode(labelText));
    return { wrapper, input };
  }

  function createSection(title, description) {
    const section = make("section", "content-section");
    const heading = make("div", "section-heading");
    heading.append(make("h2", "", title));
    if (description) {
      heading.append(make("p", "muted", description));
    }
    section.append(heading);
    return section;
  }

  function createCard(title, subtitle) {
    const card = make("article", "data-card");
    const heading = make("div", "card-heading");
    heading.append(make("h3", "", title));
    if (subtitle) {
      heading.append(make("span", "status-badge", subtitle));
    }
    card.append(heading);
    return card;
  }

  function formatMoney(amount, currency) {
    const numeric = Number(amount);
    if (!Number.isFinite(numeric)) {
      return String(amount || "0");
    }
    try {
      return new Intl.NumberFormat(undefined, {
        style: "currency",
        currency: currency || "INR"
      }).format(numeric);
    } catch (error) {
      return String(amount);
    }
  }

  function humanize(value) {
    return String(value || "")
      .split("_")
      .map(function (part) {
        return part.charAt(0).toUpperCase() + part.slice(1);
      })
      .join(" ");
  }

  function pageUrl(path, pageSize) {
    const separator = path.includes("?") ? "&" : "?";
    return path + separator + "page=1&page_size=" + (pageSize || 100);
  }

  function renderError(container, error, retry) {
    const panel = make("div", "state-panel error-state");
    panel.append(make("h2", "", "Could not load this section"));
    panel.append(make("p", "", error.message || "Please try again."));
    if (typeof retry === "function") {
      panel.append(button("Try again", retry));
    }
    container.replaceChildren(panel);
  }

  function renderLoading(container, message) {
    container.replaceChildren(make("p", "loading-state", message || "Loading…"));
  }

  function initHome() {
    const navigation = document.querySelector("#home-navigation");
    if (!navigation) {
      return;
    }
    if (api.hasSession()) {
      const dashboardLink = make("a", "button button-small", "Open dashboard");
      dashboardLink.href = "./dashboard.html";
      const logoutButton = button("Log out", function () {
        api.clearSession();
        window.location.reload();
      }, "button button-small button-quiet");
      navigation.replaceChildren(dashboardLink, logoutButton);
      api.request("/auth/me").catch(function () {
        navigation.replaceChildren(
          make("a", "", "Log in"),
          make("a", "button button-small", "Create account")
        );
        navigation.children[0].href = "./login.html";
        navigation.children[1].href = "./register.html";
      });
    }
  }

  function initAuthPage() {
    const page = document.body.dataset.page;
    const form = document.querySelector("[data-auth-form]");
    if (!form) {
      return;
    }

    if (api.hasSession()) {
      api.request("/auth/me").then(function () {
        window.location.replace("./dashboard.html");
      }).catch(function () {});
    }

    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!form.reportValidity()) {
        return;
      }

      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      submit.textContent = page === "login" ? "Signing in…" : "Creating account…";
      setFormFeedback(form, "", "");

      const formData = new FormData(form);
      const payload = {
        email: String(formData.get("email") || "").trim(),
        password: String(formData.get("password") || "")
      };
      if (page === "register") {
        payload.full_name = String(formData.get("full_name") || "").trim();
      } else {
        api.clearSession();
      }

      try {
        const response = await api.request(
          page === "register" ? "/auth/register" : "/auth/login",
          {
            method: "POST",
            body: payload,
            auth: false,
            authRedirect: false
          }
        );
        api.saveToken(response.access_token);
        setFormFeedback(form, "Signed in. Opening your dashboard…", "success");
        window.location.assign("./dashboard.html");
      } catch (error) {
        setFormFeedback(form, error.message, "error");
        submit.disabled = false;
        submit.textContent = page === "login" ? "Log in" : "Create account";
      }
    });
  }

  function initDashboard() {
    const root = document.querySelector("#dashboard-root");
    const nav = document.querySelector("#dashboard-nav");
    const logout = document.querySelector("[data-logout]");
    if (!root || !nav) {
      return;
    }
    if (!api.hasSession()) {
      window.location.replace("./login.html");
      return;
    }

    logout.addEventListener("click", function () {
      api.clearSession();
      window.location.replace("./index.html");
    });

    api.request("/auth/me").then(function (user) {
      const accountName = document.querySelector("#account-name");
      accountName.textContent = user.full_name + " · " + (roleNames[user.role] || user.role);
      const tabsByRole = {
        customer: [
          ["browse", "Restaurants & cart"],
          ["orders", "Orders, payments & reviews"],
          ["insights", "Order insights"]
        ],
        restaurant_owner: [
          ["manage", "Restaurant & menu"],
          ["owner-orders", "Restaurant orders"]
        ],
        courier: [["delivery", "Assigned deliveries"]],
        admin: [
          ["manage", "Restaurants & menus"],
          ["admin-orders", "Platform orders"],
          ["refunds", "Refund requests"],
          ["reviews", "Review moderation"]
        ]
      };
      const tabs = tabsByRole[user.role];
      if (!tabs) {
        api.clearSession();
        window.location.replace("./login.html");
        return;
      }

      let activeTab = "";
      async function go(tabName) {
        activeTab = tabName;
        Array.from(nav.querySelectorAll("button")).forEach(function (item) {
          if (item.dataset.tab === tabName) {
            item.setAttribute("aria-current", "page");
          } else {
            item.removeAttribute("aria-current");
          }
        });
        root.setAttribute("aria-busy", "true");
        renderLoading(root, "Loading live data…");
        setGlobalStatus("", "");
        const loaders = {
          browse: loadCustomerBrowse,
          orders: loadCustomerOrders,
          insights: loadCustomerInsights,
          manage: loadRestaurantManagement,
          "owner-orders": loadOwnerOrders,
          delivery: loadDeliveryOrders,
          "admin-orders": loadAdminOrders,
          refunds: loadAdminRefunds,
          reviews: loadAdminReviews
        };
        try {
          await loaders[tabName](root, user, go);
        } catch (error) {
          renderError(root, error, function () {
            go(activeTab);
          });
        } finally {
          root.setAttribute("aria-busy", "false");
        }
      }

      tabs.forEach(function (tab) {
        const navButton = button(tab[1], function () {
          go(tab[0]);
        }, "nav-tab");
        navButton.dataset.tab = tab[0];
        nav.append(navButton);
      });
      go(tabs[0][0]);
    }).catch(function (error) {
      renderError(root, error);
    });
  }

  async function loadCustomerBrowse(root, user, go) {
    const heading = createSection(
      "Find your next meal",
      "Restaurant and menu data comes directly from CampusBite."
    );
    const list = make("div", "card-grid");
    const menuArea = make("div", "menu-area");
    const cartSection = createSection(
      "Your cart",
      "Prices shown are estimates. The backend calculates the order total."
    );
    const cartContent = make("div", "cart-content");
    cartSection.append(cartContent);
    root.replaceChildren(heading, list, menuArea, cartSection);
    renderLoading(list, "Loading restaurants…");
    const response = await api.request(pageUrl("/restaurants", 100));
    list.replaceChildren();
    if (!response.items.length) {
      list.append(make("p", "empty-state", "No active restaurants are available right now."));
    }

    response.items.forEach(function (restaurant) {
      const card = createCard(restaurant.name, restaurant.is_active ? "Open" : "Closed");
      if (restaurant.description) {
        card.append(make("p", "muted", restaurant.description));
      }
      card.append(make("p", "card-meta", restaurant.address));
      const actions = make("div", "card-actions");
      actions.append(button("Browse menu", function () {
        loadRestaurantMenu(restaurant, menuArea, cartContent, go);
      }));
      actions.append(button("Read reviews", async function () {
        const reviewPanel = make("div", "review-preview");
        card.append(reviewPanel);
        renderLoading(reviewPanel, "Loading reviews…");
        try {
          const reviews = await api.request(pageUrl(
            "/restaurants/" + encodeURIComponent(restaurant.id) + "/reviews",
            20
          ));
          reviewPanel.replaceChildren(make("h4", "", "Restaurant reviews"));
          if (!reviews.items.length) {
            reviewPanel.append(make("p", "empty-state", "No reviews yet."));
          }
          reviews.items.forEach(function (review) {
            const reviewLine = make("p", "review-line");
            reviewLine.append(
              make("strong", "", review.rating + "/5 "),
              document.createTextNode(review.comment || "No written comment.")
            );
            reviewPanel.append(reviewLine);
          });
        } catch (error) {
          renderError(reviewPanel, error);
        }
      }));
      list.append(card);
    });
    renderCart(cartContent, go);
  }

  async function loadRestaurantMenu(restaurant, container, cartContainer, go) {
    container.replaceChildren();
    const section = createSection("Menu · " + restaurant.name, "Select items to add them to your cart.");
    container.append(section);
    renderLoading(section, "Loading menu…");
    const response = await api.request(pageUrl(
      "/restaurants/" + encodeURIComponent(restaurant.id) + "/menu",
      100
    ));
    section.querySelector(".loading-state").remove();
    if (!response.items.length) {
      section.append(make("p", "empty-state", "This restaurant has no available menu items."));
    }
    response.items.forEach(function (item) {
      const card = createCard(item.item_name, formatMoney(item.price));
      if (item.description) {
        card.append(make("p", "muted", item.description));
      }
      card.append(button("Add to cart", function () {
        if (cartRestaurantId && cartRestaurantId !== restaurant.id) {
          setGlobalStatus("A cart can contain items from one restaurant only. Clear it before switching.", "error");
          return;
        }
        cartRestaurantId = restaurant.id;
        const existing = cart.get(item.id);
        cart.set(item.id, {
          id: item.id,
          name: item.item_name,
          price: item.price,
          quantity: existing ? existing.quantity + 1 : 1
        });
        setGlobalStatus(item.item_name + " added to your cart.", "success");
        renderCart(cartContainer, go);
      }));
      section.append(card);
    });
  }

  function renderCart(container, go) {
    container.replaceChildren();
    if (!cart.size) {
      cartRestaurantId = null;
      container.append(make("p", "empty-state", "Your cart is empty."));
      return;
    }

    const rows = make("div", "cart-list");
    let estimatedTotal = 0;
    cart.forEach(function (item) {
      estimatedTotal += Number(item.price) * item.quantity;
      const row = make("div", "cart-row");
      const details = make("div");
      details.append(
        make("strong", "", item.name),
        make("span", "muted", formatMoney(item.price) + " each")
      );
      const controls = make("div", "quantity-controls");
      controls.append(
        button("−", function () {
          if (item.quantity <= 1) {
            cart.delete(item.id);
          } else {
            item.quantity -= 1;
          }
          renderCart(container, go);
        }, "button button-small button-quiet"),
        make("span", "quantity-value", item.quantity),
        button("+", function () {
          if (item.quantity < 100) {
            item.quantity += 1;
            renderCart(container, go);
          }
        }, "button button-small button-quiet"),
        button("Remove", function () {
          cart.delete(item.id);
          renderCart(container, go);
        }, "text-button")
      );
      row.append(details, controls);
      rows.append(row);
    });
    container.append(rows);
    container.append(make(
      "p",
      "estimated-total",
      "Estimated subtotal: " + formatMoney(estimatedTotal) + " · final price is set by the backend"
    ));

    const form = make("form", "stacked-form checkout-form");
    const fulfillment = selectField("Fulfillment", "fulfillment_type", [
      { value: "delivery", label: "Delivery" },
      { value: "pickup", label: "Pickup" }
    ], "delivery");
    const address = field("Delivery address", "delivery_address", "text", "", {
      maxLength: 300,
      placeholder: "Hostel and room"
    });
    const instructions = field(
      "Special instructions (optional)",
      "special_instructions",
      "textarea",
      "",
      { required: false, maxLength: 2000 }
    );
    const addressWrap = address.wrapper;
    fulfillment.input.addEventListener("change", function () {
      addressWrap.hidden = fulfillment.input.value !== "delivery";
      address.input.required = fulfillment.input.value === "delivery";
    });
    form.append(
      fulfillment.wrapper,
      addressWrap,
      instructions.wrapper,
      button("Place order", async function () {}, "button")
    );
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!form.reportValidity()) {
        return;
      }
      const submit = form.querySelector('button[type="submit"]');
      submit.disabled = true;
      submit.textContent = "Placing order…";
      const payload = {
        items: Array.from(cart.values()).map(function (item) {
          return { menu_item_id: item.id, quantity: item.quantity };
        }),
        fulfillment_type: fulfillment.input.value,
        special_instructions: instructions.input.value.trim() || null
      };
      if (fulfillment.input.value === "delivery") {
        payload.delivery_address = address.input.value.trim();
      }
      try {
        const order = await api.request("/orders", {
          method: "POST",
          body: payload
        });
        cart.clear();
        cartRestaurantId = null;
        await go("orders");
        setGlobalStatus(
          "Order placed. Backend total: " + formatMoney(order.total, order.currency) + ".",
          "success"
        );
      } catch (error) {
        setGlobalStatus(error.message, "error");
        submit.disabled = false;
        submit.textContent = "Place order";
      }
    });
    const submitButton = form.querySelector('button[type="button"]');
    submitButton.type = "submit";
    container.append(form);
  }

  async function loadCustomerOrders(root) {
    const section = createSection(
      "Your orders",
      "Payment status, refunds, and reviews are loaded from your account APIs."
    );
    root.replaceChildren(section);
    renderLoading(section, "Loading your orders…");
    const [orderPage, refundPage, reviewPage] = await Promise.all([
      api.request(pageUrl("/orders", 100)),
      api.request(pageUrl("/refunds", 100)),
      api.request(pageUrl("/reviews", 100))
    ]);
    section.querySelector(".loading-state").remove();
    if (!orderPage.items.length) {
      section.append(make("p", "empty-state", "You have not placed any orders yet."));
    }

    const reviewedOrders = new Map();
    reviewPage.items.forEach(function (review) {
      reviewedOrders.set(review.order_id, review);
    });
    orderPage.items.forEach(function (order) {
      const card = createCard(
        "Order " + order.id.slice(0, 8),
        humanize(order.status)
      );
      card.append(make(
        "p",
        "card-meta",
        order.placed_at + " · " + formatMoney(order.total, order.currency)
      ));
      card.append(make(
        "p",
        "muted",
        order.items.map(function (item) {
          return item.quantity + " × " + item.item_name;
        }).join(" · ")
      ));
      const paymentArea = make("div", "payment-area");
      card.append(paymentArea);
      renderPaymentStatus(order, paymentArea);
      renderCustomerReview(order, reviewedOrders.get(order.id), card);
      section.append(card);
    });

    const refundSection = createSection("Refund requests", "Only your own refund records are shown.");
    if (!refundPage.items.length) {
      refundSection.append(make("p", "empty-state", "No refund requests."));
    } else {
      refundPage.items.forEach(function (refund) {
        const row = make("p", "list-row");
        row.textContent =
          "Order " + refund.order_id.slice(0, 8) +
          " · " + formatMoney(refund.amount, refund.currency) +
          " · " + humanize(refund.status) +
          (refund.reason ? " · " + refund.reason : "");
        refundSection.append(row);
      });
    }

    const reviewSection = createSection("Your reviews", "Reviews attached to your completed orders.");
    if (!reviewPage.items.length) {
      reviewSection.append(make("p", "empty-state", "You have not reviewed an order yet."));
    } else {
      reviewPage.items.forEach(function (review) {
        const row = make("p", "list-row");
        row.textContent = review.rating + "/5 · " +
          (review.comment || "No written comment.") +
          " · Order " + review.order_id.slice(0, 8);
        reviewSection.append(row);
      });
    }
    root.append(refundSection, reviewSection);
  }

  function renderPaymentStatus(order, container) {
    container.replaceChildren(button("Load payment status", async function () {
      renderLoading(container, "Checking payment…");
      try {
        const payment = await api.request(
          "/orders/" + encodeURIComponent(order.id) + "/payment"
        );
        showPaymentRecord(order, payment, container);
      } catch (error) {
        if (error.status === 404) {
          showPaymentRecord(order, null, container);
        } else {
          renderError(container, error, function () {
            renderPaymentStatus(order, container);
          });
        }
      }
    }));
  }

  function showPaymentRecord(order, payment, container) {
    container.replaceChildren();
    if (payment) {
      const status = make(
        "p",
        "payment-status",
        "Payment: " + humanize(payment.status) + " · " +
          formatMoney(payment.amount, payment.currency)
      );
      container.append(status);
      if (
        payment.status === "succeeded" &&
        ["delivered", "completed"].includes(order.status)
      ) {
        renderRefundForm(order, container);
      }
      return;
    }

    container.append(make("p", "muted", "No payment has been recorded for this order."));
    const form = make("form", "inline-form");
    const outcome = selectField("Dummy result", "outcome", [
      { value: "succeeded", label: "Simulate success" },
      { value: "failed", label: "Simulate failure" }
    ], "succeeded");
    const submit = make("button", "button button-small", "Record dummy payment");
    submit.type = "submit";
    form.append(outcome.wrapper, submit);
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      submit.disabled = true;
      try {
        const result = await api.request(
          "/orders/" + encodeURIComponent(order.id) + "/payments",
          {
            method: "POST",
            body: { outcome: outcome.input.value }
          }
        );
        showPaymentRecord(order, result, container);
        setGlobalStatus("Dummy payment recorded: " + humanize(result.status) + ".", "success");
      } catch (error) {
        addAlert(container, error.message, "error");
        submit.disabled = false;
      }
    });
    container.append(form);
  }

  function renderRefundForm(order, container) {
    const details = make("details", "action-details");
    details.append(make("summary", "", "Request a refund"));
    const form = make("form", "stacked-form");
    const amount = field("Amount", "amount", "number", order.total, {
      min: "0.01",
      step: "0.01"
    });
    const reason = field("Reason", "reason", "text", "", {
      maxLength: 1000,
      placeholder: "Tell us why you are requesting a refund"
    });
    const submit = make("button", "button button-small", "Submit refund request");
    submit.type = "submit";
    form.append(amount.wrapper, reason.wrapper, submit);
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!form.reportValidity()) {
        return;
      }
      submit.disabled = true;
      try {
        await api.request(
          "/orders/" + encodeURIComponent(order.id) + "/refunds",
          {
            method: "POST",
            body: {
              amount: amount.input.value,
              reason: reason.input.value.trim()
            }
          }
        );
        setGlobalStatus("Refund request submitted for review.", "success");
        details.replaceChildren(make("p", "inline-message success", "Refund request submitted."));
      } catch (error) {
        addAlert(form, error.message, "error");
        submit.disabled = false;
      }
    });
    details.append(form);
    container.append(details);
  }

  function renderCustomerReview(order, existingReview, card) {
    if (!["delivered", "completed"].includes(order.status)) {
      return;
    }
    if (existingReview) {
      card.append(make(
        "p",
        "inline-message success",
        "Your review: " + existingReview.rating + "/5" +
          (existingReview.comment ? " · " + existingReview.comment : "")
      ));
      return;
    }

    const details = make("details", "action-details");
    details.append(make("summary", "", "Review this restaurant"));
    const form = make("form", "inline-form");
    const rating = selectField("Rating", "rating", [
      { value: "5", label: "5 · Excellent" },
      { value: "4", label: "4 · Good" },
      { value: "3", label: "3 · Okay" },
      { value: "2", label: "2 · Poor" },
      { value: "1", label: "1 · Very poor" }
    ], "5");
    const comment = field("Comment (optional)", "comment", "text", "", {
      required: false,
      maxLength: 2000
    });
    const submit = make("button", "button button-small", "Submit review");
    submit.type = "submit";
    form.append(rating.wrapper, comment.wrapper, submit);
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      submit.disabled = true;
      try {
        const review = await api.request(
          "/orders/" + encodeURIComponent(order.id) + "/reviews",
          {
            method: "POST",
            body: {
              rating: Number(rating.input.value),
              comment: comment.input.value.trim() || null
            }
          }
        );
        details.replaceChildren(make(
          "p",
          "inline-message success",
          "Review submitted: " + review.rating + "/5."
        ));
      } catch (error) {
        addAlert(form, error.message, "error");
        submit.disabled = false;
      }
    });
    details.append(form);
    card.append(details);
  }

  async function loadCustomerInsights(root) {
    const section = createSection(
      "Your order insights",
      "Insights use only your aggregated order history and require Gemini to be configured."
    );
    const action = button("Generate insights", async function () {
      action.disabled = true;
      action.textContent = "Generating…";
      result.replaceChildren(make("p", "loading-state", "Requesting insights…"));
      try {
        const response = await api.request("/insights/orders");
        result.replaceChildren(
          make("p", "insight-summary", response.summary),
          make("h3", "", "Highlights"),
          listFromText(response.highlights),
          make("h3", "", "Suggestions"),
          listFromText(response.suggestions)
        );
      } catch (error) {
        renderError(result, error, function () {
          action.disabled = false;
          action.textContent = "Try again";
        });
      } finally {
        action.disabled = false;
        action.textContent = "Generate insights";
      }
    });
    const result = make("div", "insights-result");
    section.append(action, result);
    root.replaceChildren(section);
  }

  function listFromText(items) {
    const list = make("ul", "insight-list");
    items.forEach(function (item) {
      list.append(make("li", "", item));
    });
    return list;
  }

  async function loadRestaurantManagement(root, user, go) {
    const admin = user.role === "admin";
    const section = createSection(
      admin ? "Platform restaurants" : "Your restaurant",
      admin
        ? "Manage authorized platform restaurants and their menus."
        : "Manage your own restaurant profile and menu."
    );
    root.replaceChildren(section);
    renderLoading(section, "Loading restaurant records…");
    const page = await api.request(pageUrl("/owner/restaurants", 100));
    section.querySelector(".loading-state").remove();
    const restaurants = page.items;

    if (restaurants.length) {
      const chooser = selectField(
        "Select restaurant",
        "restaurant_id",
        restaurants.map(function (restaurant) {
          return { value: restaurant.id, label: restaurant.name + (restaurant.is_active ? "" : " · inactive") };
        }),
        restaurants.some(function (item) { return item.id === selectedRestaurantId; })
          ? selectedRestaurantId
          : restaurants[0].id
      );
      selectedRestaurantId = chooser.input.value;
      chooser.input.addEventListener("change", function () {
        selectedRestaurantId = chooser.input.value;
        go("manage");
      });
      section.append(chooser.wrapper);
      const selected = restaurants.find(function (item) {
        return item.id === selectedRestaurantId;
      });
      if (selected) {
        renderRestaurantForm(section, selected, user, go);
        await loadOwnerMenu(section, selected, go);
      }
    } else {
      section.append(make(
        "p",
        "empty-state",
        admin
          ? "No restaurant records exist yet."
          : "You do not have a restaurant yet. Create one to start managing a menu."
      ));
    }

    const createDetails = make("details", "action-details");
    createDetails.open = restaurants.length === 0;
    createDetails.append(make(
      "summary",
      "",
      restaurants.length ? "Add another restaurant" : "Create restaurant"
    ));
    renderRestaurantForm(createDetails, null, user, go);
    section.append(createDetails);
  }

  function renderRestaurantForm(parent, restaurant, user, go) {
    const form = make("form", "stacked-form editor-form");
    form.append(make("h3", "", restaurant ? "Restaurant details" : "New restaurant"));
    const name = field("Restaurant name", "name", "text", restaurant && restaurant.name, {
      maxLength: 160
    });
    const slug = field("URL slug", "slug", "text", restaurant && restaurant.slug, {
      maxLength: 180,
      placeholder: "campus-cafe"
    });
    const address = field("Address", "address", "text", restaurant && restaurant.address, {
      maxLength: 300
    });
    const description = field(
      "Description",
      "description",
      "textarea",
      restaurant && restaurant.description,
      { required: false, maxLength: 4000 }
    );
    const phone = field("Phone", "phone", "tel", restaurant && restaurant.phone, {
      required: false,
      maxLength: 32
    });
    form.append(name.wrapper, slug.wrapper, address.wrapper, description.wrapper, phone.wrapper);
    let ownerField;
    if (!restaurant && user.role === "admin") {
      ownerField = field("Restaurant owner user ID", "owner_id", "text", "", {
        placeholder: "UUID of an active restaurant owner"
      });
      form.append(ownerField.wrapper);
    }
    let activeField;
    if (restaurant) {
      activeField = checkboxField("Accepting orders", "is_active", restaurant.is_active);
      form.append(activeField.wrapper);
    }
    const save = make("button", "button button-small", restaurant ? "Save restaurant" : "Create restaurant");
    save.type = "submit";
    form.append(save);
    if (restaurant) {
      form.append(button("Delete restaurant", async function () {
        if (!window.confirm("Delete this restaurant? The backend blocks deletion when it has menu items or orders.")) {
          return;
        }
        try {
          await api.request("/restaurants/" + encodeURIComponent(restaurant.id), {
            method: "DELETE"
          });
          selectedRestaurantId = null;
          await go("manage");
          setGlobalStatus("Restaurant deleted.", "success");
        } catch (error) {
          addAlert(form, error.message, "error");
        }
      }, "button button-small button-danger"));
    }
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!form.reportValidity()) {
        return;
      }
      save.disabled = true;
      const payload = {
        name: name.input.value.trim(),
        slug: slug.input.value.trim(),
        address: address.input.value.trim(),
        description: description.input.value.trim() || null,
        phone: phone.input.value.trim() || null
      };
      const method = restaurant ? "PUT" : "POST";
      const path = restaurant
        ? "/restaurants/" + encodeURIComponent(restaurant.id)
        : "/restaurants";
      if (restaurant) {
        payload.is_active = activeField.input.checked;
      } else if (ownerField) {
        payload.owner_id = ownerField.input.value.trim();
      }
      try {
        const saved = await api.request(path, { method, body: payload });
        selectedRestaurantId = saved.id;
        await go("manage");
        setGlobalStatus("Restaurant saved.", "success");
      } catch (error) {
        addAlert(form, error.message, "error");
        save.disabled = false;
      }
    });
    parent.append(form);
  }

  async function loadOwnerMenu(parent, restaurant, go) {
    const section = createSection(
      "Menu · " + restaurant.name,
      "The backend remains authoritative for availability and prices."
    );
    parent.append(section);
    renderLoading(section, "Loading menu items…");
    const page = await api.request(pageUrl(
      "/restaurants/" + encodeURIComponent(restaurant.id) + "/menu",
      100
    ));
    section.querySelector(".loading-state").remove();
    if (!page.items.length) {
      section.append(make("p", "empty-state", "No menu items have been added."));
    }
    page.items.forEach(function (item) {
      renderMenuEditor(section, item, go);
    });
    const details = make("details", "action-details");
    details.open = page.items.length === 0;
    details.append(make("summary", "", "Add menu item"));
    renderMenuEditor(details, null, go, restaurant);
    section.append(details);
  }

  function renderMenuEditor(parent, item, go, restaurant) {
    const form = make("form", "stacked-form menu-editor");
    if (item) {
      form.append(make("h4", "", item.item_name));
    }
    const name = field("Item name", "item_name", "text", item && item.item_name, {
      maxLength: 160
    });
    const description = field(
      "Description",
      "description",
      "textarea",
      item && item.description,
      { required: false, maxLength: 4000 }
    );
    const price = field("Price", "price", "number", item && item.price, {
      min: "0",
      step: "0.01"
    });
    form.append(name.wrapper, description.wrapper, price.wrapper);
    const availability = checkboxField(
      "Available for ordering",
      "availability",
      item ? item.availability : true
    );
    form.append(availability.wrapper);
    const save = make("button", "button button-small", item ? "Save item" : "Add item");
    save.type = "submit";
    form.append(save);
    if (item) {
      form.append(button("Delete item", async function () {
        if (!window.confirm("Delete this menu item?")) {
          return;
        }
        try {
          await api.request("/menu/" + encodeURIComponent(item.id), { method: "DELETE" });
          await go("manage");
          setGlobalStatus("Menu item deleted.", "success");
        } catch (error) {
          addAlert(form, error.message, "error");
        }
      }, "button button-small button-danger"));
    }
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      if (!form.reportValidity()) {
        return;
      }
      save.disabled = true;
      const payload = {
        item_name: name.input.value.trim(),
        description: description.input.value.trim() || null,
        price: price.input.value,
        availability: availability.input.checked
      };
      try {
        await api.request(
          item ? "/menu/" + encodeURIComponent(item.id) :
            "/restaurants/" + encodeURIComponent(restaurant.id) + "/menu",
          { method: item ? "PUT" : "POST", body: payload }
        );
        await go("manage");
        setGlobalStatus("Menu item saved.", "success");
      } catch (error) {
        addAlert(form, error.message, "error");
        save.disabled = false;
      }
    });
    parent.append(form);
  }

  async function loadOwnerOrders(root, user) {
    const section = createSection(
      "Restaurant orders",
      "Orders are scoped to your restaurant. Only active delivery partners can be assigned."
    );
    root.replaceChildren(section);
    renderLoading(section, "Loading your restaurants…");
    const restaurantPage = await api.request(pageUrl("/owner/restaurants", 100));
    section.querySelector(".loading-state").remove();
    if (!restaurantPage.items.length) {
      section.append(make("p", "empty-state", "Create a restaurant before managing orders."));
      return;
    }

    const restaurants = restaurantPage.items;
    const selected = restaurants.find(function (item) {
      return item.id === selectedRestaurantId;
    }) || restaurants[0];
    selectedRestaurantId = selected.id;
    const chooser = selectField(
      "Restaurant",
      "restaurant_id",
      restaurants.map(function (item) {
        return { value: item.id, label: item.name };
      }),
      selected.id
    );
    chooser.input.addEventListener("change", function () {
      selectedRestaurantId = chooser.input.value;
      loadOwnerOrders(root, user).catch(function (error) {
        renderError(root, error, function () { loadOwnerOrders(root, user); });
      });
    });
    section.append(chooser.wrapper);
    const [orders, partners] = await Promise.all([
      api.request(pageUrl(
        "/restaurants/" + encodeURIComponent(selected.id) + "/orders",
        100
      )),
      api.request(pageUrl("/delivery/partners", 100))
    ]);
    if (!orders.items.length) {
      section.append(make("p", "empty-state", "No orders for this restaurant yet."));
    }
    orders.items.forEach(function (order) {
      const card = createOrderCard(order);
      if (
        order.status === "new" &&
        order.fulfillment_type === "delivery"
      ) {
        const assignForm = make("form", "inline-form");
        const partner = selectField(
          "Assign delivery partner",
          "delivery_partner_id",
          partners.items.map(function (item) {
            return { value: item.id, label: item.full_name + " · " + item.id.slice(0, 8) };
          }),
          partners.items.length ? partners.items[0].id : ""
        );
        const assign = make("button", "button button-small", "Assign");
        assign.type = "submit";
        if (!partners.items.length) {
          assign.disabled = true;
          addAlert(assignForm, "No active delivery partners are available.", "info");
        } else {
          assignForm.append(partner.wrapper);
        }
        assignForm.append(assign);
        assignForm.addEventListener("submit", async function (event) {
          event.preventDefault();
          if (!partner.input.value) {
            return;
          }
          assign.disabled = true;
          try {
            await api.request(
              "/restaurants/" + encodeURIComponent(selected.id) +
                "/orders/" + encodeURIComponent(order.id) +
                "/delivery-partners/" + encodeURIComponent(partner.input.value),
              { method: "PUT" }
            );
            setGlobalStatus("Delivery partner assigned.", "success");
            await loadOwnerOrders(root, user);
          } catch (error) {
            addAlert(assignForm, error.message, "error");
            assign.disabled = false;
          }
        });
        card.append(assignForm);
      }
      section.append(card);
    });
  }

  function createOrderCard(order) {
    const card = createCard(
      "Order " + order.id.slice(0, 8),
      humanize(order.status)
    );
    card.append(make(
      "p",
      "card-meta",
      formatMoney(order.total, order.currency) + " · " + humanize(order.fulfillment_type)
    ));
    card.append(make(
      "p",
      "muted",
      order.items.map(function (item) {
        return item.quantity + " × " + item.item_name;
      }).join(" · ")
    ));
    if (order.delivery_address) {
      card.append(make("p", "card-meta", "Delivery: " + order.delivery_address));
    }
    if (order.special_instructions) {
      card.append(make("p", "muted", "Instructions: " + order.special_instructions));
    }
    return card;
  }

  async function loadDeliveryOrders(root, user, go) {
    const section = createSection(
      "Assigned deliveries",
      "You can advance only orders assigned to your account."
    );
    root.replaceChildren(section);
    renderLoading(section, "Loading assigned orders…");
    const page = await api.request(pageUrl("/delivery/orders", 100));
    section.querySelector(".loading-state").remove();
    if (!page.items.length) {
      section.append(make("p", "empty-state", "No orders are assigned to you."));
    }
    page.items.forEach(function (order) {
      const card = createOrderCard(order);
      let nextStatus = "";
      let label = "";
      if (order.status === "assigned") {
        nextStatus = "out_for_delivery";
        label = "Start delivery";
      } else if (order.status === "out_for_delivery") {
        nextStatus = "delivered";
        label = "Mark delivered";
      }
      if (nextStatus) {
        card.append(button(label, async function (event) {
          const action = event.currentTarget;
          action.disabled = true;
          try {
            await api.request(
              "/delivery/orders/" + encodeURIComponent(order.id) + "/status",
              { method: "PATCH", body: { status: nextStatus } }
            );
            await go("delivery");
            setGlobalStatus("Delivery status updated.", "success");
          } catch (error) {
            addAlert(card, error.message, "error");
            action.disabled = false;
          }
        }));
      }
      section.append(card);
    });
  }

  async function loadAdminOrders(root) {
    const section = createSection("Platform orders", "Administrative view of platform orders.");
    root.replaceChildren(section);
    renderLoading(section, "Loading orders…");
    const page = await api.request(pageUrl("/orders", 100));
    section.querySelector(".loading-state").remove();
    if (!page.items.length) {
      section.append(make("p", "empty-state", "No orders have been placed."));
    }
    page.items.forEach(function (order) {
      const card = createOrderCard(order);
      card.append(make(
        "p",
        "card-meta",
        "Customer " + order.customer_id.slice(0, 8) +
          " · Restaurant " + order.restaurant_id.slice(0, 8)
      ));
      section.append(card);
    });
  }

  async function loadAdminRefunds(root) {
    const section = createSection("Refund requests", "Review simulated refunds; no money is transferred.");
    root.replaceChildren(section);
    renderLoading(section, "Loading refund requests…");
    const page = await api.request(pageUrl("/refunds", 100));
    section.querySelector(".loading-state").remove();
    if (!page.items.length) {
      section.append(make("p", "empty-state", "No refund requests need review."));
    }
    page.items.forEach(function (refund) {
      const card = createCard(
        "Refund " + refund.id.slice(0, 8),
        humanize(refund.status)
      );
      card.append(make(
        "p",
        "card-meta",
        "Order " + refund.order_id.slice(0, 8) + " · " +
          formatMoney(refund.amount, refund.currency)
      ));
      card.append(make("p", "muted", refund.reason || "No reason provided."));
      if (refund.status === "pending") {
        const actions = make("div", "card-actions");
        ["succeeded", "failed"].forEach(function (decision) {
          actions.append(button(
            decision === "succeeded" ? "Approve" : "Mark failed",
            async function () {
              try {
                await api.request(
                  "/admin/refunds/" + encodeURIComponent(refund.id),
                  { method: "PATCH", body: { status: decision } }
                );
                setGlobalStatus("Refund request processed.", "success");
                await loadAdminRefunds(root);
              } catch (error) {
                addAlert(card, error.message, "error");
              }
            },
            decision === "failed"
              ? "button button-small button-quiet"
              : "button button-small"
          ));
        });
        card.append(actions);
      }
      section.append(card);
    });
  }

  async function loadAdminReviews(root) {
    const section = createSection("Review moderation", "Remove reviews that violate platform rules.");
    root.replaceChildren(section);
    renderLoading(section, "Loading reviews…");
    const page = await api.request(pageUrl("/reviews", 100));
    section.querySelector(".loading-state").remove();
    if (!page.items.length) {
      section.append(make("p", "empty-state", "No reviews are available."));
    }
    page.items.forEach(function (review) {
      const card = createCard(
        review.rating + "/5 · Order " + review.order_id.slice(0, 8),
        "Review"
      );
      card.append(make("p", "muted", review.comment || "No written comment."));
      card.append(button("Remove review", async function () {
        if (!window.confirm("Remove this review?")) {
          return;
        }
        try {
          await api.request(
            "/admin/reviews/" + encodeURIComponent(review.id),
            { method: "DELETE" }
          );
          setGlobalStatus("Review removed.", "success");
          await loadAdminReviews(root);
        } catch (error) {
          addAlert(card, error.message, "error");
        }
      }, "button button-small button-danger"));
      section.append(card);
    });
  }

  const page = document.body.dataset.page;
  if (page === "home") {
    initHome();
  } else if (page === "login" || page === "register") {
    initAuthPage();
  } else if (page === "dashboard") {
    initDashboard();
  }
})();
