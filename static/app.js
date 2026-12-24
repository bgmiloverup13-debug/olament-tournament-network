const state = { user: null, tournaments: [], authMode: "login", toastTimer: null, editingTournamentId: null, currentConversation: null, tournamentPayment: null };
const $ = (selector) => document.querySelector(selector);
const escapeHTML = (value = "") => String(value).replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
}[character]));
const gameCovers = {
  valorant: "photo-1542751371-adc38448a05e",
  "league of legends": "photo-1511512578047-dfb367046420",
  "rocket league": "photo-1593305841991-05c297ba4575",
  "counter-strike 2": "photo-1542751371-adc38448a05e",
  fortnite: "photo-1535223289827-42f1e9919769",
  "apex legends": "photo-1519389950473-47ba0277781c",
};

function gameCover(game) {
  const photo = gameCovers[String(game).toLowerCase()] || "photo-1542751371-adc38448a05e";
  return `https://images.unsplash.com/${photo}?auto=format&fit=crop&w=900&q=82`;
}

function setButtonLoading(button, loading) {
  if (!button) return;
  if (loading) {
    button.classList.add("is-loading");
    button.disabled = true;
    button.setAttribute("aria-busy", "true");
  } else {
    button.classList.remove("is-loading");
    button.disabled = false;
    button.removeAttribute("aria-busy");
  }
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || "Something went wrong. Please try again.");
  return payload;
}

function showToast(message) {
  const toast = $("#toast");
  toast.textContent = message;
  toast.classList.add("is-visible");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => toast.classList.remove("is-visible"), 3000);
}

function formatDate(value, options = {}) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date to be announced";
  return new Intl.DateTimeFormat(undefined, {
    month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit", ...options,
  }).format(date);
}

function messageMarkup(value) {
  return escapeHTML(value).replace(
    /(https?:\/\/[^\s<]+)/g,
    '<a href="$1" target="_blank" rel="noopener noreferrer">$1</a>',
  ).replace(/\n/g, "<br>");
}

function messageListMarkup(messages, emptyText, canManageOwnMessages = false) {
  if (!messages.length) return `<p class="chat-empty">${escapeHTML(emptyText)}</p>`;
  return messages.map((message) => `<article class="chat-message">
    <div class="chat-message-heading"><strong>${escapeHTML(message.display_name)}</strong><span>${escapeHTML(formatDate(message.created_at))}</span></div>
    <div class="chat-message-body">${messageMarkup(message.body)}</div>
    ${canManageOwnMessages && message.is_mine ? `<div class="chat-message-actions">
      <button class="text-button" type="button" data-action="edit-chat-message" data-id="${message.id}">Edit</button>
      <button class="text-button chat-delete-button" type="button" data-action="delete-chat-message" data-id="${message.id}">Delete</button>
    </div>
    <form class="chat-edit-form" data-id="${message.id}" hidden>
      <label class="form-label">Edit message<textarea name="body" maxlength="1000" rows="3" required>${escapeHTML(message.body)}</textarea></label>
      <div class="chat-edit-actions">
        <button class="button button-primary button-small" type="submit">Save</button>
        <button class="button button-outline button-small" type="button" data-action="cancel-chat-edit">Cancel</button>
      </div>
    </form>` : ""}
  </article>`).join("");
}

function setUser(user) {
  state.user = user;
  const slot = $("#account-slot");
  const createAction = $("#organizer-action");
  $("#admin-nav").hidden = user?.role !== "admin";
  if (user) {
    slot.innerHTML = `<span class="account-name">${escapeHTML(user.display_name)}<small class="account-role">${escapeHTML(user.role)}</small></span><button class="button button-quiet button-small" type="button" data-action="logout">Sign out</button>`;
  } else {
    slot.innerHTML = '<button class="button button-outline button-small" type="button" data-action="show-auth" data-mode="login">Sign in</button>';
  }
  createAction.innerHTML = user?.role === "organizer"
    ? '<button class="button button-primary" type="button" data-action="create">+ Post a tournament</button>'
    : "";
  $("#hero-guest-actions").hidden = Boolean(user);
  $("#global-chat-form").hidden = !user;
  $("#global-chat-signin").hidden = Boolean(user);
}

function tournamentCard(tournament, index) {
  const canJoin = state.user?.role !== "organizer";
  const location = tournament.location || (tournament.play_mode === "Online" ? "Online" : "Location TBA");
  return `<article class="tournament-card" style="animation-delay:${Math.min(index, 8) * 35}ms">
    <div class="card-top">
      <img class="card-game-image" src="${gameCover(tournament.game)}" alt="" loading="lazy">
      <span class="card-game">${escapeHTML(tournament.game)}</span>
      <span class="card-format">${escapeHTML(tournament.play_mode)}</span>
    </div>
    <div class="card-body">
      <p class="card-kicker">${escapeHTML(tournament.skill_level)} · ${escapeHTML(tournament.platform)} · Entry: ${escapeHTML(tournament.entry_fee || "Free")}</p>
      <h3 class="card-title">${escapeHTML(tournament.title)}</h3>
      <div class="card-meta">
        <span><i class="meta-dot"></i>${escapeHTML(formatDate(tournament.starts_at))}</span>
        <span><span class="meta-icon" aria-hidden="true">⌖</span>${escapeHTML(location)}</span>
        <span>By <button class="text-button organizer-profile-link" type="button" data-action="organizer-profile" data-id="${tournament.organizer_id}">${escapeHTML(tournament.organizer)}</button></span>
      </div>
      <div class="card-bottom">
        <span class="spots"><strong>${tournament.spots_left}</strong><span> / ${tournament.capacity} spots</span></span>
        <div class="card-actions">
          ${tournament.stream_url ? `<a class="button button-outline button-small" href="${escapeHTML(tournament.stream_url)}" target="_blank" rel="noopener noreferrer">Watch live</a>` : ""}
          <button class="button button-quiet button-small card-detail-action" type="button" data-action="detail" data-id="${tournament.id}">View details</button>
          ${canJoin ? `<button class="button button-primary button-small" type="button" data-action="join" data-id="${tournament.id}" ${tournament.spots_left === 0 ? "disabled" : ""}>${tournament.spots_left === 0 ? "Full" : "Join tournament"}</button>` : ""}
        </div>
      </div>
    </div>
  </article>`;
}

function renderTournamentResults() {
  const selectedSkill = $("#skill-filter").value;
  const tournaments = state.tournaments.filter((tournament) => !selectedSkill || tournament.skill_level === selectedSkill);
  $("#tournament-list").innerHTML = tournaments.map(tournamentCard).join("");
  $("#result-count").textContent = `(${tournaments.length})`;
  $("#empty-state").hidden = tournaments.length > 0;
  $("#tournament-list").hidden = tournaments.length === 0;
}

async function loadTournaments() {
  const params = new URLSearchParams();
  if ($("#search-input").value.trim()) params.set("q", $("#search-input").value.trim());
  if ($("#game-filter").value) params.set("game", $("#game-filter").value);
  if ($("#mode-filter").value) params.set("mode", $("#mode-filter").value);
  const list = $("#tournament-list");
  list.hidden = false;
  $("#empty-state").hidden = true;
  list.setAttribute("aria-busy", "true");
  list.innerHTML = '<div class="tournament-skeleton"></div><div class="tournament-skeleton"></div><div class="tournament-skeleton"></div>';
  try {
    const { tournaments } = await api(`/api/tournaments?${params}`);
    state.tournaments = tournaments;
    renderTournamentResults();
  } catch (error) {
    list.innerHTML = `<p class="load-error" role="alert">${escapeHTML(error.message)}</p>`;
    $("#empty-state").hidden = true;
    showToast(error.message);
  } finally {
    list.removeAttribute("aria-busy");
  }
}

function organizerCard(organizer) {
  const initials = escapeHTML(organizer.display_name.slice(0, 1).toUpperCase());
  const tournamentLabel = `${organizer.tournament_count} tournament${organizer.tournament_count === 1 ? "" : "s"}`;
  return `<button class="organizer-card" type="button" data-action="organizer-profile" data-id="${organizer.id}">
    <span class="organizer-avatar" aria-hidden="true">${initials}</span>
    <span class="organizer-card-copy">
      <strong>${escapeHTML(organizer.display_name)}</strong>
      <span>${escapeHTML(organizer.organization || "Independent organizer")}</span>
      <small>${tournamentLabel}</small>
    </span>
    <span class="organizer-card-arrow" aria-hidden="true">→</span>
  </button>`;
}

async function showOrganizers() {
  $("#discover-view").hidden = true;
  $("#dashboard-view").hidden = true;
  $("#global-chat-view").hidden = true;
  $("#organizers-view").hidden = false;
  document.querySelectorAll(".nav-link").forEach((link) => link.classList.toggle("is-active", link.dataset.action === "organizers"));
  try {
    const { organizers } = await api("/api/organizers");
    $("#organizer-list").innerHTML = organizers.map(organizerCard).join("");
    $("#organizer-empty-state").hidden = organizers.length > 0;
  } catch (error) {
    showToast(error.message);
  }
}

async function showOrganizerProfile(id) {
  try {
    const { organizer, tournaments } = await api(`/api/organizers/${id}`);
    $("#organizer-profile-title").textContent = organizer.display_name;
    $("#organizer-profile-organization").textContent = organizer.organization || "Independent organizer";
    $("#organizer-profile-tournaments").innerHTML = tournaments.length
      ? `<h3>Tournaments</h3>${tournaments.map((tournament) => {
        const status = new Date(tournament.starts_at).getTime() > Date.now() ? "Upcoming" : "Past";
        return `<article class="organizer-profile-tournament">
          <div><span class="organizer-event-status">${status}</span><h4>${escapeHTML(tournament.title)}</h4>
            <p>${escapeHTML(tournament.game)} · ${escapeHTML(tournament.platform)} · ${escapeHTML(formatDate(tournament.starts_at))}</p>
            <p>Entry: ${escapeHTML(tournament.entry_fee || "Free")}</p>
          </div>
          <button class="button button-outline button-small" type="button" data-action="organizer-tournament" data-id="${tournament.id}">View event</button>
        </article>`;
      }).join("")}`
      : '<p class="chat-empty">This organizer has not posted any tournaments yet.</p>';
    if (!$("#organizer-profile-dialog").open) $("#organizer-profile-dialog").showModal();
  } catch (error) {
    showToast(error.message);
  }
}

function showAuth(mode = "login") {
  setAuthMode(mode);
  $("#auth-error").hidden = true;
  $("#auth-dialog").showModal();
}

function setAuthMode(mode) {
  state.authMode = mode;
  const register = mode === "register";
  const password = $("#auth-form [name=password]");
  const passwordToggle = $("#auth-form [data-action=toggle-password]");
  $("#register-fields").hidden = !register;
  $("#auth-title").textContent = register ? "Create your account" : "Welcome to OlaMent";
  $("#auth-copy").textContent = register ? "Meet players and find the right tournament." : "Sign in to find your next matchup.";
  $("#auth-submit").textContent = register ? "Create account" : "Sign in";
  $("#switch-question").textContent = register ? "Already have an account?" : "New to OlaMent?";
  $("#auth-switch").textContent = register ? "Sign in" : "Create an account";
  $("#register-fields [name=display_name]").required = register;
  password.autocomplete = register ? "new-password" : "current-password";
  password.type = "password";
  passwordToggle.textContent = "Show";
  passwordToggle.setAttribute("aria-label", "Show password");
  passwordToggle.setAttribute("aria-pressed", "false");
  updateRoleFields();
}

function updateRoleFields() {
  const role = $("#account-role").value;
  $("#player-fields").hidden = role !== "player";
  $("#organization-field").hidden = role !== "organizer";
}

async function openCreateDialog() {
  if (!state.user) return showAuth("register");
  if (state.user.role !== "organizer") return showToast("Organizer accounts can publish tournaments.");
  const { payment } = await api("/api/tournament-payment-info");
  state.tournamentPayment = payment;
  state.editingTournamentId = null;
  $("#create-form").reset();
  $("#tournament-payment-fields").disabled = false;
  $("#tournament-payment-copy").textContent =
    `Pay the fixed ${payment.currency} ${payment.amount} publishing fee to OlaMent admin before submitting.`;
  $("#tournament-payment-link").href = payment.payment_url;
  $("#tournament-payment-link").hidden = false;
  $("#create-title").textContent = "Post a tournament";
  $("#create-copy").textContent = "Your tournament will be published after an admin approves the listing-fee payment.";
  $("#create-submit").textContent = "Publish tournament";
  const localStart = new Date(Date.now() + 86400000);
  localStart.setMinutes(localStart.getMinutes() - localStart.getTimezoneOffset());
  $("#create-form [name=starts_at]").min = localStart.toISOString().slice(0, 16);
  $("#create-error").hidden = true;
  $("#create-dialog").showModal();
}

async function openEditDialog(id) {
  try {
    const { tournament } = await api(`/api/tournaments/${id}`);
    if (tournament.organizer_id !== state.user?.id && state.user?.role !== "admin") {
      return showToast("Only the tournament organizer or an admin can edit it.");
    }
    if (new Date(tournament.starts_at).getTime() <= Date.now()) {
      return showToast("Only upcoming tournaments can be edited.");
    }
    const form = $("#create-form");
    form.reset();
    $("#tournament-payment-fields").disabled = true;
    $("#tournament-payment-link").hidden = true;
    for (const field of [
      "title", "game", "platform", "play_mode", "location", "starts_at", "capacity",
      "skill_level", "description", "entry_fee", "payment_url", "payment_instructions", "stream_url",
    ]) {
      form.elements.namedItem(field).value = tournament[field] ?? "";
    }
    state.editingTournamentId = tournament.id;
    $("#create-title").textContent = "Edit tournament";
    $("#create-copy").textContent = "Update your upcoming tournament details.";
    $("#create-submit").textContent = "Save changes";
    const localNow = new Date();
    localNow.setMinutes(localNow.getMinutes() - localNow.getTimezoneOffset());
    form.elements.namedItem("starts_at").min = localNow.toISOString().slice(0, 16);
    $("#create-error").hidden = true;
    if (!$("#create-dialog").open) $("#create-dialog").showModal();
  } catch (error) {
    showToast(error.message);
  }
}

function registrationConfirmation(tournament) {
  return tournament.entry_fee
    ? "Request submitted. Review the payment details and arrange payment directly with the organizer."
    : "Spot requested. The organizer will review your entry.";
}

async function showTournament(id) {
  try {
    const { tournament } = await api(`/api/tournaments/${id}`);
    const location = tournament.location || (tournament.play_mode === "Online" ? "Online" : "Location TBA");
    const registration = tournament.my_registration;
    let action = "";
    let chatSection = "";
    if (state.user?.role === "player") {
      action = registration && ["pending", "accepted"].includes(registration.status)
        ? `<p class="status-pill ${escapeHTML(registration.status)}">Request ${escapeHTML(registration.status)}</p>`
        : `<form id="detail-join-form" data-id="${tournament.id}"><label class="form-label">Message to organizer <span class="optional-label">(optional)</span><textarea name="note" maxlength="500" rows="2" placeholder="Introduce yourself or share your player tag"></textarea></label><button class="button button-primary button-wide" type="submit" ${tournament.spots_left === 0 ? "disabled" : ""}>${tournament.spots_left === 0 ? "Tournament full" : "Request a spot"}</button></form>`;
    } else if (!state.user) {
      action = '<button class="button button-primary button-wide" type="button" data-action="show-auth" data-mode="register">Sign in to request a spot</button>';
    }
    if (tournament.can_message_organizer) {
      action += `<button class="button button-outline button-wide message-organizer-button" type="button" data-action="player-conversation" data-id="${tournament.id}">Message organizer</button>`;
    }
    if (tournament.can_chat) {
      chatSection = `<section class="tournament-chat-section">
        <div class="chat-panel-heading"><h3>Tournament chat</h3><button class="button button-outline button-small" type="button" data-action="refresh-tournament-chat" data-id="${tournament.id}">Refresh</button></div>
        <div class="chat-messages tournament-chat-messages" id="tournament-chat-messages"></div>
        ${state.user?.role === "organizer" ? `<form id="tournament-chat-form" class="chat-compose" data-id="${tournament.id}">
          <label class="form-label">Message or game link<textarea name="body" maxlength="1000" rows="2" required placeholder="Write to accepted players and the organizer"></textarea></label>
          <button class="button button-primary button-small" type="submit">Send message</button>
        </form>` : '<p class="chat-signin">Only the tournament organizer can post messages or game links here.</p>'}
      </section>`;
    } else if (registration?.status === "pending") {
      chatSection = '<p class="chat-signin">Tournament chat becomes available when the organizer accepts your registration.</p>';
    }
    $("#detail-content").innerHTML = `<div class="detail-banner">
        <img src="${gameCover(tournament.game)}" alt="" fetchpriority="high">
        <span>${escapeHTML(tournament.game)} <i>·</i> ${escapeHTML(tournament.play_mode)}</span>
      </div>
      <p class="detail-game">${escapeHTML(tournament.game)} · ${escapeHTML(tournament.platform)}</p>
      <h2 class="detail-title" id="detail-title">${escapeHTML(tournament.title)}</h2>
      <p class="detail-organizer">Organized by <button class="text-button organizer-profile-link" type="button" data-action="organizer-profile" data-id="${tournament.organizer_id}">${escapeHTML(tournament.organizer)}</button></p>
      <div class="detail-facts">
        <div class="detail-fact"><span>Starts</span><strong>${escapeHTML(formatDate(tournament.starts_at))}</strong></div>
        <div class="detail-fact"><span>Format</span><strong>${escapeHTML(tournament.play_mode)} · ${escapeHTML(location)}</strong></div>
        <div class="detail-fact"><span>Level</span><strong>${escapeHTML(tournament.skill_level)}</strong></div>
        <div class="detail-fact"><span>Entry fee</span><strong>${escapeHTML(tournament.entry_fee || "Free")}</strong></div>
        <div class="detail-fact"><span>Open spots</span><strong>${tournament.spots_left} of ${tournament.capacity}</strong></div>
      </div>
      <p class="detail-description">${escapeHTML(tournament.description || "The organizer has not added extra event details yet.")}</p>
      ${tournament.payment_url || tournament.payment_instructions ? `<section class="payment-details"><h3>Payment details</h3>
        ${tournament.payment_url ? `<p><a href="${escapeHTML(tournament.payment_url)}" target="_blank" rel="noopener noreferrer">Pay the entry fee</a></p>` : ""}
        ${tournament.payment_instructions ? `<p>${escapeHTML(tournament.payment_instructions).replace(/\n/g, "<br>")}</p>` : ""}
        <p class="payment-note">Payment is arranged directly with the organizer and is not processed or verified by OlaMent.</p>
      </section>` : ""}
      ${tournament.stream_url ? `<section class="live-stream"><h3>Watch live</h3>
        <a class="button button-outline" href="${escapeHTML(tournament.stream_url)}" target="_blank" rel="noopener noreferrer">Open livestream</a>
        <p>Livestream opens in a new tab.</p>
      </section>` : ""}
      ${chatSection}
      ${action}`;
    if (!$("#detail-dialog").open) $("#detail-dialog").showModal();
    if (tournament.can_chat) await loadTournamentChat(tournament.id);
    return tournament;
  } catch (error) {
    showToast(error.message);
  }
}

function statusPill(status) {
  return `<span class="status-pill ${escapeHTML(status)}">${escapeHTML(status)}</span>`;
}

function organizerDashboard(tournaments, payments = [], paymentInfo = {}) {
  const registrations = tournaments.flatMap((tournament) => tournament.registrations);
  const pendingCount = registrations.filter((registration) => registration.status === "pending").length;
  const activeCount = registrations.filter((registration) => registration.status === "accepted").length;
  const publishedCount = tournaments.filter((tournament) => tournament.status === "published").length;
  const paymentReviewCount = tournaments.filter((tournament) =>
    tournament.status === "pending_payment" && tournament.payment_status === "pending"
  ).length;
  const summary = `<div class="dashboard-stats">
    <article class="dashboard-stat"><span>Published tournaments</span><strong>${publishedCount}</strong><small>Events in your arena</small></article>
    <article class="dashboard-stat"><span>Total registrations</span><strong>${registrations.length}</strong><small>Across all your events</small></article>
    <article class="dashboard-stat dashboard-stat-accent"><span>Pending requests</span><strong>${pendingCount}</strong><small>Players waiting for a response</small></article>
    <article class="dashboard-stat"><span>Accepted players</span><strong>${activeCount}</strong><small>Ready to compete</small></article>
    <article class="dashboard-stat"><span>Payments in review</span><strong>${paymentReviewCount}</strong><small>Awaiting OlaMent admin approval</small></article>
  </div>
  <div class="dashboard-section-heading"><div><p class="eyebrow">YOUR EVENTS</p><h2>Your tournaments</h2></div>
    <button class="button button-primary" type="button" data-action="create">+ Create tournament</button>
  </div>
  <section class="admin-table-section organizer-payment-section">
    <div class="dashboard-section-heading"><div><p class="eyebrow">OTHER ADMIN PAYMENTS</p><h2>Submit an additional payment</h2></div></div>
    <p class="payment-note">Tournament listing fees must be paid from the tournament form so the payment can be reviewed before publication.</p>
    <form id="organizer-payment-form" class="payment-submit-form">
      <label class="form-label">Amount<input name="amount" type="number" min="0.01" step="0.01" required placeholder="2500"></label>
      <label class="form-label">Currency<input name="currency" maxlength="10" value="INR" required></label>
      <label class="form-label">Payment method<select name="method" required><option value="">Select method</option><option>UPI</option><option>Bank transfer</option><option>Card</option><option>Cash</option></select></label>
      <label class="form-label">Transaction reference<input name="transaction_reference" maxlength="120" placeholder="UPI or bank reference"></label>
      <label class="form-label">Proof link <span class="optional-label">(optional)</span><input name="proof_url" type="url" maxlength="500" placeholder="https://..."></label>
      <label class="form-label">Notes<textarea name="notes" maxlength="1000" rows="2" placeholder="Add payment details"></textarea></label>
      <button class="button button-primary" type="submit">Submit payment</button>
    </form>
    ${payments.length ? `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Amount</th><th>Method</th><th>Reference</th><th>Status</th><th>Submitted</th></tr></thead><tbody>${payments.map((payment) => `<tr><td>${escapeHTML(payment.currency)} ${escapeHTML(payment.amount)}</td><td>${escapeHTML(payment.method)}</td><td>${escapeHTML(payment.transaction_reference || "-")}</td><td><span class="status-pill ${escapeHTML(payment.status)}">${escapeHTML(payment.status)}</span></td><td>${escapeHTML(formatDate(payment.created_at))}</td></tr>`).join("")}</tbody></table></div>` : '<p class="dashboard-group-empty">No payments submitted yet.</p>'}
  </section>`;
  if (!tournaments.length) return `${summary}<div class="dashboard-empty"><span class="empty-mark" aria-hidden="true">+</span><h3>Your next tournament starts here.</h3><p>Post an event and players can request a place on your roster.</p><button class="button button-primary" type="button" data-action="create">+ Post a tournament</button></div>`;
  return `${summary}${tournaments.map((tournament) => {
    const editButton = new Date(tournament.starts_at).getTime() > Date.now()
      ? `<button class="button button-outline button-small" type="button" data-action="edit-tournament" data-id="${tournament.id}">Edit</button>`
      : "";
    const announcementForm = tournament.active_players
      ? `<form class="announcement-form" data-id="${tournament.id}">
          <label class="form-label">Announcement or game link for active players<textarea name="body" maxlength="1000" rows="2" required placeholder="Share an update or a link"></textarea></label>
          <button class="button button-outline button-small" type="submit">Send update</button>
        </form>`
      : "";
    const conversationList = tournament.conversations?.length
      ? `<div class="organizer-conversations"><h3>Player messages</h3>${tournament.conversations.map((conversation) => `
          <div class="organizer-conversation-row">
            <div><strong>${escapeHTML(conversation.display_name)}</strong><div class="conversation-preview">${messageMarkup(conversation.last_message || "")}</div></div>
            <button class="button button-outline button-small" type="button" data-action="organizer-conversation" data-id="${conversation.id}">Open</button>
          </div>
        `).join("")}</div>`
      : "";
    const publicationStatus = tournament.status === "published"
      ? '<span class="status-pill published">Published</span>'
      : `<span class="status-pill ${escapeHTML(tournament.payment_status || "pending")}">${tournament.payment_status === "rejected" ? "Payment rejected" : "Payment pending review"}</span>`;
    const paymentResubmission = tournament.status === "pending_payment" && tournament.payment_status === "rejected"
      ? `<section class="tournament-payment-retry">
          <p>Pay ${escapeHTML(paymentInfo.currency)} ${escapeHTML(paymentInfo.amount)} to the OlaMent admin, then submit the new transaction reference.</p>
          <a class="button button-outline button-small" href="${escapeHTML(paymentInfo.payment_url)}" target="_blank" rel="noopener noreferrer">Pay admin via UPI</a>
          <form class="tournament-payment-resubmit-form" data-id="${tournament.id}">
            <label class="form-label">New UPI transaction reference<input name="transaction_reference" maxlength="120" required></label>
            <label class="form-label">Payment proof link <span class="optional-label">(optional)</span><input name="proof_url" type="url" maxlength="500" placeholder="https://..."></label>
            <button class="button button-primary button-small" type="submit">Resubmit for approval</button>
          </form>
        </section>`
      : "";
    return `<section class="dashboard-tournament">
    <div class="dashboard-tournament-head">
      <div><h2>${escapeHTML(tournament.title)}</h2><div class="dashboard-subline">${escapeHTML(tournament.game)} · ${escapeHTML(formatDate(tournament.starts_at))} · ${tournament.spots_left} spots left</div></div>
      <div class="dashboard-tournament-tools">${editButton}${publicationStatus}${tournament.status === "published" ? `<span class="request-count">${tournament.registrations.filter((item) => item.status === "pending").length} PENDING</span>` : ""}</div>
    </div>
    ${paymentResubmission}
    ${announcementForm}
    ${conversationList}
    ${tournament.registrations.length ? `<div class="request-list">${tournament.registrations.map((registration) => `<div class="request-row">
      <div><div class="player-name">${escapeHTML(registration.display_name)}</div><div class="player-handle">${escapeHTML(registration.handle ? `@${registration.handle}` : registration.region || "OlaMent player")}</div><button class="text-button player-profile-button" type="button" data-action="player-info" data-id="${registration.id}">View player profile</button></div>
      ${statusPill(registration.status)}
      <div class="request-note">${escapeHTML(registration.note || "No message added")}</div>
      <div class="request-actions">${registration.status === "pending" ? `<button class="button button-primary button-small" type="button" data-action="registration-status" data-id="${registration.id}" data-status="accepted">Accept</button><button class="button button-outline button-small" type="button" data-action="registration-status" data-id="${registration.id}" data-status="rejected">Decline</button>` : ""}</div>
    </div>`).join("")}</div>` : `<div class="dashboard-empty"><h3>No player requests yet</h3><p>Your event is live on the discovery board.</p></div>`}
  </section>`;
  }).join("")}`;
}

async function showPlayerDetails(registrationId) {
  try {
    const { player } = await api(`/api/registrations/${registrationId}/player`);
    const fields = [
      ["Display name", player.display_name],
      ["Email", player.email],
      ["Player tag", player.handle ? `@${player.handle}` : ""],
      ["Region", player.region],
      ["Organization", player.organization],
    ];
    $("#player-dialog-content").innerHTML = `<div class="detail-facts player-profile-facts">${fields.map(([label, value]) => `
      <div class="detail-fact"><span>${escapeHTML(label)}</span><strong>${escapeHTML(value || "Not provided")}</strong></div>
    `).join("")}</div><p class="player-profile-note">This profile is visible only to the organizer of this tournament.</p>`;
    if (!$("#player-dialog").open) $("#player-dialog").showModal();
  } catch (error) {
    showToast(error.message);
  }
}

async function loadCurrentConversation() {
  const current = state.currentConversation;
  if (!current) return;
  const endpoint = current.mode === "player"
    ? `/api/tournaments/${current.tournamentId}/organizer-conversation`
    : `/api/organizer/conversations/${current.conversationId}`;
  const data = await api(endpoint);
  current.conversationId = data.conversation_id;
  $("#conversation-title").textContent = `Conversation with ${data.other_name}`;
  $("#conversation-copy").textContent = data.tournament_title;
  $("#conversation-messages").innerHTML = messageListMarkup(data.messages, "No messages yet. Send the first message.");
}

async function openPlayerConversation(tournamentId) {
  state.currentConversation = { mode: "player", tournamentId, conversationId: null };
  try {
    await loadCurrentConversation();
    if (!$("#conversation-dialog").open) $("#conversation-dialog").showModal();
  } catch (error) {
    state.currentConversation = null;
    showToast(error.message);
  }
}

async function openOrganizerConversation(conversationId) {
  state.currentConversation = { mode: "organizer", conversationId };
  try {
    await loadCurrentConversation();
    if (!$("#conversation-dialog").open) $("#conversation-dialog").showModal();
  } catch (error) {
    state.currentConversation = null;
    showToast(error.message);
  }
}

function playerDashboard(registrations) {
  const profile = state.user;
  const isPast = (entry) => new Date(entry.starts_at).getTime() < Date.now();
  const requests = registrations.filter((entry) => !isPast(entry));
  const history = registrations.filter(isPast);
  const groups = [
    ["pending", "Pending registrations"],
    ["accepted", "Accepted registrations"],
    ["rejected", "Declined requests"],
    ["withdrawn", "Withdrawn requests"],
  ];
  const registrationCard = (entry, past = false) => `<article class="player-registration">
    <div class="registration-title"><span class="registration-game">${escapeHTML(entry.game)}</span><h3>${escapeHTML(entry.title)}</h3><div class="dashboard-subline">Hosted by ${escapeHTML(entry.organizer_name)}</div>
      ${entry.announcements?.length ? `<div class="organizer-announcements"><strong>Organizer updates</strong>${entry.announcements.map((message) => `<div class="organizer-announcement"><span>${escapeHTML(formatDate(message.created_at))}</span><div>${messageMarkup(message.body)}</div></div>`).join("")}</div>` : ""}
    </div>
    <div class="registration-date">${escapeHTML(formatDate(entry.starts_at))}</div>
    ${statusPill(entry.status)}
    <div class="registration-actions">
      <button class="button button-outline button-small" type="button" data-action="detail" data-id="${entry.id}">Details</button>
      ${!past && ["pending", "accepted"].includes(entry.status) ? `<button class="button button-quiet button-small" type="button" data-action="withdraw" data-id="${entry.registration_id}">Withdraw</button>` : ""}
    </div>
  </article>`;
  const requestSections = groups.map(([status, title]) => {
    const items = requests.filter((entry) => entry.status === status);
    return `<section class="registration-group"><div class="registration-group-heading"><h3>${title}</h3><span>${items.length}</span></div>
      ${items.length ? items.map((entry) => registrationCard(entry)).join("") : `<p class="dashboard-group-empty">No ${title.toLowerCase()}.</p>`}
    </section>`;
  }).join("");
  return `<section class="player-profile-card">
      <div class="profile-avatar" aria-hidden="true">${escapeHTML((profile?.display_name || "P").slice(0, 1).toUpperCase())}</div>
      <div class="profile-copy"><span>PLAYER PROFILE</span><h2>${escapeHTML(profile?.display_name || "Player")}</h2>
        <p>${escapeHTML(profile?.email || "")}</p><small>${escapeHTML(profile?.handle ? `@${profile.handle}` : "OlaMent player")}${profile?.region ? ` · ${escapeHTML(profile.region)}` : ""}</small>
      </div>
      <span class="profile-role">PLAYER</span>
    </section>
    <div class="dashboard-stats player-dashboard-stats">
      <article class="dashboard-stat"><span>My requests</span><strong>${requests.length}</strong><small>Upcoming tournament entries</small></article>
      <article class="dashboard-stat"><span>Pending</span><strong>${requests.filter((entry) => entry.status === "pending").length}</strong><small>Awaiting organizer response</small></article>
      <article class="dashboard-stat"><span>Accepted</span><strong>${requests.filter((entry) => entry.status === "accepted").length}</strong><small>You're on the roster</small></article>
      <article class="dashboard-stat"><span>Tournament history</span><strong>${history.length}</strong><small>Past events</small></article>
    </div>
    <div class="dashboard-section-heading"><div><p class="eyebrow">YOUR MATCHUPS</p><h2>My tournament requests</h2></div>
      <button class="button button-outline" type="button" data-action="discover">Explore tournaments <span aria-hidden="true">↗</span></button>
    </div>
    ${requests.length ? requestSections : `<div class="dashboard-empty"><span class="empty-mark" aria-hidden="true">↗</span><h3>Your next matchup is out there.</h3><p>Find an event and request a place on the roster.</p><button class="button button-primary" type="button" data-action="discover">Explore tournaments</button></div>`}
    <section class="registration-group history-group"><div class="registration-group-heading"><div><p class="eyebrow">PAST MATCHUPS</p><h3>Tournament history</h3></div><span>${history.length}</span></div>
      ${history.length ? history.map((entry) => registrationCard(entry, true)).join("") : '<p class="dashboard-group-empty">Your completed tournaments will appear here.</p>'}
    </section>`;
}

function adminDashboard(data) {
  const stats = data.stats || {};
  const users = data.users || [];
  const tournaments = data.tournaments || [];
  const payments = data.payments || [];
  return `<div class="dashboard-stats">
    <article class="dashboard-stat"><span>Total users</span><strong>${stats.users || 0}</strong><small>${stats.players || 0} players · ${stats.organizers || 0} organizers</small></article>
    <article class="dashboard-stat"><span>Tournaments</span><strong>${stats.tournaments || 0}</strong><small>Published on the network</small></article>
    <article class="dashboard-stat dashboard-stat-accent"><span>Pending payments</span><strong>${stats.pending_payments || 0}</strong><small>Waiting for review</small></article>
  </div>
  <section class="admin-table-section">
    <div class="dashboard-section-heading"><div><p class="eyebrow">PAYMENT REVIEW</p><h2>Organizer payments</h2></div></div>
    ${payments.length ? `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Organizer</th><th>Tournament</th><th>Amount</th><th>Method</th><th>Reference</th><th>Proof</th><th>Status</th><th>Action</th></tr></thead><tbody>${payments.map((payment) => `<tr><td><strong>${escapeHTML(payment.organizer_name)}</strong><small>${escapeHTML(payment.organizer_email)}</small></td><td>${escapeHTML(payment.tournament_title || "General admin payment")}</td><td>${escapeHTML(payment.currency)} ${escapeHTML(payment.amount)}</td><td>${escapeHTML(payment.method)}</td><td>${escapeHTML(payment.transaction_reference || "-")}</td><td>${payment.proof_url ? `<a href="${escapeHTML(payment.proof_url)}" target="_blank" rel="noopener noreferrer">Open proof</a>` : "-"}</td><td><span class="status-pill ${escapeHTML(payment.status)}">${escapeHTML(payment.status)}</span></td><td>${payment.status === "pending" ? `<button class="text-button" type="button" data-action="review-payment" data-id="${payment.id}" data-status="approved">Approve</button><button class="text-button chat-delete-button" type="button" data-action="review-payment" data-id="${payment.id}" data-status="rejected">Reject</button>` : payment.status === "rejected" ? `<button class="text-button" type="button" data-action="review-payment" data-id="${payment.id}" data-status="pending">Reopen review</button>` : "-"}</td></tr>`).join("")}</tbody></table></div>` : '<p class="dashboard-group-empty">No organizer payments submitted.</p>'}
  </section>
  <section class="admin-table-section">
    <div class="dashboard-section-heading"><div><p class="eyebrow">ACCOUNT CONTROL</p><h2>All users</h2></div></div>
    ${users.length ? `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>User</th><th>Email</th><th>Role</th><th>Tournaments</th><th>Actions</th></tr></thead><tbody>${users.map((user) => `<tr><td><strong>${escapeHTML(user.display_name)}</strong><small>${escapeHTML(user.organization || user.region || "")}</small></td><td>${escapeHTML(user.email)}</td><td><select class="admin-role-select" data-action="change-user-role" data-id="${user.id}" aria-label="Role for ${escapeHTML(user.display_name)}"><option value="player" ${user.role === "player" ? "selected" : ""}>Player</option><option value="organizer" ${user.role === "organizer" ? "selected" : ""}>Organizer</option></select></td><td>${user.tournament_count}</td><td><button class="text-button chat-delete-button" type="button" data-action="delete-user" data-id="${user.id}">Delete</button></td></tr>`).join("")}</tbody></table></div>` : '<p class="dashboard-group-empty">No users found.</p>'}
  </section>
  <section class="admin-table-section">
    <div class="dashboard-section-heading"><div><p class="eyebrow">CONTENT CONTROL</p><h2>All tournaments</h2></div></div>
    ${tournaments.length ? `<div class="admin-table-wrap"><table class="admin-table"><thead><tr><th>Tournament</th><th>Organizer</th><th>Starts</th><th>Capacity</th><th>Status</th><th>Actions</th></tr></thead><tbody>${tournaments.map((tournament) => `<tr><td><strong>${escapeHTML(tournament.title)}</strong><small>${escapeHTML(tournament.game)}</small></td><td>${escapeHTML(tournament.organizer_name)}</td><td>${escapeHTML(formatDate(tournament.starts_at))}</td><td>${tournament.capacity}</td><td><span class="status-pill ${escapeHTML(tournament.status === "published" ? "published" : (tournament.payment_status || "pending"))}">${escapeHTML(tournament.status === "published" ? "Published" : (tournament.payment_status === "rejected" ? "Payment rejected" : "Payment pending"))}</span></td><td><button class="text-button" type="button" data-action="edit-tournament" data-id="${tournament.id}">Edit</button><button class="text-button chat-delete-button" type="button" data-action="delete-tournament" data-id="${tournament.id}">Delete</button></td></tr>`).join("")}</tbody></table></div>` : '<p class="dashboard-group-empty">No tournaments found.</p>'}
  </section>`;
}

async function showAdmin() {
  if (state.user?.role !== "admin") return showToast("Admin access is required.");
  try {
    const data = await api("/api/admin");
    $("#discover-view").hidden = true;
    $("#dashboard-view").hidden = false;
    $("#organizers-view").hidden = true;
    $("#global-chat-view").hidden = true;
    document.querySelectorAll(".nav-link").forEach((link) => link.classList.toggle("is-active", link.dataset.action === "admin"));
    $("#dashboard-title").textContent = "OlaMent admin panel";
    $("#dashboard-copy").textContent = "Manage users, tournaments, registrations, chats, and organizer payments.";
    $("#dashboard-content").innerHTML = adminDashboard(data);
  } catch (error) {
    showToast(error.message);
  }
}

async function showDashboard() {
  if (!state.user) return showAuth("login");
  try {
    const data = await api("/api/dashboard");
    $("#discover-view").hidden = true;
    $("#dashboard-view").hidden = false;
    $("#organizers-view").hidden = true;
    $("#global-chat-view").hidden = true;
    document.querySelectorAll(".nav-link").forEach((link) => link.classList.toggle("is-active", link.dataset.action === "dashboard"));
    $("#dashboard-title").textContent = `Welcome back, ${state.user.display_name}`;
    $("#dashboard-copy").textContent = data.role === "admin"
      ? "Manage all OlaMent users, tournaments, and payments."
      : data.role === "organizer"
        ? "Your arena is ready. Review registrations, payments, and build your next lineup."
        : "Track your requests, meet your organizers, and get ready to compete.";
    if (data.role === "admin") {
      $("#dashboard-content").innerHTML = adminDashboard(data);
      return;
    }
    $("#dashboard-content").innerHTML = data.role === "organizer"
      ? organizerDashboard(data.tournaments, data.payments, data.payment_info)
      : playerDashboard(data.registrations);
  } catch (error) {
    showToast(error.message);
  }
}

async function showDiscover() {
  $("#dashboard-view").hidden = true;
  $("#organizers-view").hidden = true;
  $("#global-chat-view").hidden = true;
  $("#discover-view").hidden = false;
  document.querySelectorAll(".nav-link").forEach((link) => link.classList.toggle("is-active", link.dataset.action === "discover"));
  try {
    await loadTournaments();
  } catch (error) {
    showToast(error.message);
  }
}

async function loadGlobalChat() {
  const { messages } = await api("/api/chat/global");
  $("#global-chat-messages").innerHTML = messageListMarkup(messages, "No community messages yet.", true);
}

async function showGlobalChat() {
  $("#discover-view").hidden = true;
  $("#dashboard-view").hidden = true;
  $("#organizers-view").hidden = true;
  $("#global-chat-view").hidden = false;
  document.querySelectorAll(".nav-link").forEach((link) => link.classList.toggle("is-active", link.dataset.action === "global-chat"));
  try {
    await loadGlobalChat();
  } catch (error) {
    showToast(error.message);
  }
}

async function loadTournamentChat(tournamentId) {
  try {
    const { messages } = await api(`/api/tournaments/${tournamentId}/chat`);
    const container = $("#tournament-chat-messages");
    if (container) container.innerHTML = messageListMarkup(messages, "No tournament messages yet.");
  } catch (error) {
    showToast(error.message);
  }
}

document.body.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const { action, id } = button.dataset;
  try {
    if (action === "show-auth") {
      showAuth(button.dataset.mode || "login");
      if (button.dataset.role) {
        $("#account-role").value = button.dataset.role;
        updateRoleFields();
      }
    }
    if (action === "toggle-auth-mode") setAuthMode(state.authMode === "login" ? "register" : "login");
    if (action === "toggle-password") {
      const password = $("#auth-form [name=password]");
      const visible = password.type === "password";
      password.type = visible ? "text" : "password";
      button.textContent = visible ? "Hide" : "Show";
      button.setAttribute("aria-label", visible ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", String(visible));
    }
    if (action === "popular-game") {
      $("#game-filter").value = button.dataset.game;
      document.querySelectorAll(".game-chip").forEach((chip) => {
        chip.classList.toggle("is-active", chip === button);
        chip.setAttribute("aria-pressed", String(chip === button));
      });
      await loadTournaments();
    }
    if (action === "clear-filters") {
      clearTimeout(searchTimer);
      $("#search-input").value = "";
      $("#game-filter").value = "";
      $("#mode-filter").value = "";
      $("#skill-filter").value = "";
      document.querySelectorAll(".game-chip").forEach((chip) => {
        chip.classList.remove("is-active");
        chip.setAttribute("aria-pressed", "false");
      });
      await loadTournaments();
    }
    if (action === "close-dialog") button.closest("dialog").close();
    if (action === "create") await openCreateDialog();
    if (action === "edit-tournament") await openEditDialog(id);
    if (action === "dashboard") await showDashboard();
    if (action === "admin") await showAdmin();
    if (action === "discover") await showDiscover();
    if (action === "organizers") await showOrganizers();
    if (action === "organizer-profile") {
      if ($("#detail-dialog").open) $("#detail-dialog").close();
      await showOrganizerProfile(id);
    }
    if (action === "organizer-tournament") {
      if ($("#organizer-profile-dialog").open) $("#organizer-profile-dialog").close();
      await showTournament(id);
    }
    if (action === "global-chat") await showGlobalChat();
    if (action === "refresh-global-chat") await loadGlobalChat();
    if (action === "edit-chat-message") {
      const article = button.closest(".chat-message");
      article.querySelector(".chat-message-body").hidden = true;
      article.querySelector(".chat-message-actions").hidden = true;
      const form = article.querySelector(".chat-edit-form");
      form.hidden = false;
      form.querySelector("textarea").focus();
    }
    if (action === "cancel-chat-edit") {
      const article = button.closest(".chat-message");
      article.querySelector(".chat-message-body").hidden = false;
      article.querySelector(".chat-message-actions").hidden = false;
      article.querySelector(".chat-edit-form").hidden = true;
    }
    if (action === "delete-chat-message") {
      if (!window.confirm("Delete this community message?")) return;
      await api(`/api/chat/global/${id}`, { method: "DELETE" });
      await loadGlobalChat();
      showToast("Message deleted.");
    }
    if (action === "refresh-tournament-chat") await loadTournamentChat(id);
    if (action === "detail") await showTournament(id);
    if (action === "player-info") await showPlayerDetails(id);
    if (action === "player-conversation") await openPlayerConversation(id);
    if (action === "organizer-conversation") await openOrganizerConversation(id);
    if (action === "refresh-conversation") await loadCurrentConversation();
    if (action === "join") {
      if (!state.user) return showAuth("register");
      if (state.user.role !== "player") return showToast("Player accounts can request a tournament spot.");
      const { tournament } = await api(`/api/tournaments/${id}`);
      if (tournament.my_registration && ["pending", "accepted"].includes(tournament.my_registration.status)) return showToast("You already have an active request.");
      await api(`/api/tournaments/${id}/join`, { method: "POST", body: JSON.stringify({}) });
      await loadTournaments();
      await showTournament(id);
      showToast(registrationConfirmation(tournament));
    }
    if (action === "logout") {
      await api("/api/auth/logout", { method: "POST", body: "{}" });
      state.currentConversation = null;
      setUser(null);
      await showDiscover();
      showToast("You are signed out.");
    }
    if (action === "registration-status") {
      await api(`/api/registrations/${id}`, { method: "PATCH", body: JSON.stringify({ status: button.dataset.status }) });
      await showDashboard();
      showToast(`Player ${button.dataset.status}.`);
    }
    if (action === "withdraw") {
      await api(`/api/registrations/${id}/withdraw`, { method: "POST", body: "{}" });
      await showDashboard();
      showToast("Registration withdrawn.");
    }
    if (action === "review-payment") {
      await api(`/api/admin/payments/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: button.dataset.status }),
      });
      await showAdmin();
      showToast(button.dataset.status === "pending"
        ? "Payment reopened for review."
        : `Payment ${button.dataset.status}.`);
    }
    if (action === "delete-user") {
      if (!window.confirm("Delete this user and their related data?")) return;
      await api(`/api/admin/users/${id}`, { method: "DELETE" });
      await showAdmin();
      showToast("User deleted.");
    }
    if (action === "delete-tournament") {
      if (!window.confirm("Delete this tournament and its registrations?")) return;
      await api(`/api/admin/tournaments/${id}`, { method: "DELETE" });
      await showAdmin();
      showToast("Tournament deleted.");
    }
  } catch (error) {
    showToast(error.message);
  }
});

$("#auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  const endpoint = state.authMode === "register" ? "/api/auth/register" : "/api/auth/login";
  const submitButton = $("#auth-submit");
  setButtonLoading(submitButton, true);
  $("#auth-error").hidden = true;
  try {
    const response = await api(endpoint, { method: "POST", body: JSON.stringify(data) });
    setUser(response.user);
    $("#auth-dialog").close();
    form.reset();
    setAuthMode("login");
    showToast(`Welcome${response.user.display_name ? `, ${response.user.display_name}` : " back"}.`);
    await showDiscover();
  } catch (error) {
    $("#auth-error").textContent = error.message;
    $("#auth-error").hidden = false;
  } finally {
    setButtonLoading(submitButton, false);
  }
});

$("#account-role").addEventListener("change", updateRoleFields);

$("#create-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  const isEditing = state.editingTournamentId !== null;
  const endpoint = isEditing
    ? `/api/tournaments/${state.editingTournamentId}`
    : "/api/tournaments";
  const method = isEditing ? "PATCH" : "POST";
  const submitButton = $("#create-submit");
  setButtonLoading(submitButton, true);
  $("#create-error").hidden = true;
  try {
    await api(endpoint, { method, body: JSON.stringify(data) });
    $("#create-dialog").close();
    form.reset();
    $("#tournament-payment-fields").disabled = false;
    state.editingTournamentId = null;
    $("#create-title").textContent = "Post a tournament";
    $("#create-copy").textContent = "Set the details. Players can request a spot and you choose the lineup.";
    $("#create-submit").textContent = "Publish tournament";
    if (isEditing) {
      if (state.user?.role === "admin") await showAdmin();
      else await showDashboard();
    } else {
      await showDashboard();
    }
    showToast(isEditing
      ? "Tournament details updated."
      : "Payment submitted. Your tournament will appear after admin approval.");
  } catch (error) {
    $("#create-error").textContent = error.message;
    $("#create-error").hidden = false;
  } finally {
    setButtonLoading(submitButton, false);
  }
});

$("#global-chat-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const body = new FormData(form).get("body");
  try {
    await api("/api/chat/global", { method: "POST", body: JSON.stringify({ body }) });
    form.reset();
    await loadGlobalChat();
  } catch (error) {
    showToast(error.message);
  }
});

$("#global-chat-messages").addEventListener("submit", async (event) => {
  if (!event.target.matches(".chat-edit-form")) return;
  event.preventDefault();
  const form = event.target;
  const body = new FormData(form).get("body");
  try {
    await api(`/api/chat/global/${form.dataset.id}`, { method: "PATCH", body: JSON.stringify({ body }) });
    await loadGlobalChat();
    showToast("Message updated.");
  } catch (error) {
    showToast(error.message);
  }
});

$("#conversation-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const current = state.currentConversation;
  if (!current) return;
  const form = event.currentTarget;
  const body = new FormData(form).get("body");
  const endpoint = current.mode === "player"
    ? `/api/tournaments/${current.tournamentId}/organizer-conversation`
    : `/api/organizer/conversations/${current.conversationId}/messages`;
  try {
    await api(endpoint, { method: "POST", body: JSON.stringify({ body }) });
    form.reset();
    await loadCurrentConversation();
  } catch (error) {
    showToast(error.message);
  }
});

$("#conversation-dialog").addEventListener("close", () => {
  state.currentConversation = null;
  $("#conversation-messages").textContent = "";
  $("#conversation-form").reset();
});

$("#dashboard-content").addEventListener("submit", async (event) => {
  if (event.target.id === "organizer-payment-form") {
    event.preventDefault();
    const form = event.target;
    const data = Object.fromEntries(new FormData(form));
    try {
      await api("/api/organizer/payments", {
        method: "POST",
        body: JSON.stringify(data),
      });
      form.reset();
      await showDashboard();
      showToast("Payment submitted to the OlaMent admin.");
    } catch (error) {
      showToast(error.message);
    }
    return;
  }
  if (event.target.matches(".tournament-payment-resubmit-form")) {
    event.preventDefault();
    const form = event.target;
    try {
      await api(`/api/organizer/tournaments/${form.dataset.id}/payment`, {
        method: "POST",
        body: JSON.stringify(Object.fromEntries(new FormData(form))),
      });
      await showDashboard();
      showToast("Payment resubmitted for admin approval.");
    } catch (error) {
      showToast(error.message);
    }
    return;
  }
  if (!event.target.matches(".announcement-form")) return;
  event.preventDefault();
  const form = event.target;
  const body = new FormData(form).get("body");
  try {
    await api(`/api/tournaments/${form.dataset.id}/announcements`, {
      method: "POST", body: JSON.stringify({ body }),
    });
    await showDashboard();
    showToast("Update sent to active players.");
  } catch (error) {
    showToast(error.message);
  }
});

$("#dashboard-content").addEventListener("change", async (event) => {
  if (!event.target.matches(".admin-role-select")) return;
  const select = event.target;
  try {
    await api(`/api/admin/users/${select.dataset.id}/role`, {
      method: "PATCH",
      body: JSON.stringify({ role: select.value }),
    });
    await showAdmin();
    showToast("User role updated.");
  } catch (error) {
    showToast(error.message);
  }
});

$("#detail-dialog").addEventListener("submit", async (event) => {
  if (event.target.id === "tournament-chat-form") {
    event.preventDefault();
    const form = event.target;
    const body = new FormData(form).get("body");
    try {
      await api(`/api/tournaments/${form.dataset.id}/chat`, {
        method: "POST", body: JSON.stringify({ body }),
      });
      form.reset();
      await loadTournamentChat(form.dataset.id);
    } catch (error) {
      showToast(error.message);
    }
    return;
  }
  if (event.target.id !== "detail-join-form") return;
  event.preventDefault();
  const form = event.target;
  try {
    await api(`/api/tournaments/${form.dataset.id}/join`, {
      method: "POST", body: JSON.stringify({ note: new FormData(form).get("note") }),
    });
    await loadTournaments();
    const tournament = await showTournament(form.dataset.id);
    if (tournament) showToast(registrationConfirmation(tournament));
  } catch (error) {
    showToast(error.message);
  }
});

let searchTimer;
$("#search-input").addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadTournaments, 180);
});
$("#game-filter").addEventListener("change", () => {
  document.querySelectorAll(".game-chip").forEach((chip) => {
    const active = chip.dataset.game === $("#game-filter").value;
    chip.classList.toggle("is-active", active);
    chip.setAttribute("aria-pressed", String(active));
  });
  loadTournaments();
});
$("#mode-filter").addEventListener("change", loadTournaments);
$("#skill-filter").addEventListener("change", renderTournamentResults);

async function initialize() {
  try {
    const { user } = await api("/api/me");
    setUser(user);
    await loadTournaments();
  } catch (error) {
    showToast(error.message);
  }
}

initialize();