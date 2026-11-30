import { api, jsonBody, patchBody } from "../api/client";
import { pageScaffold } from "../components/page";
import { openModal } from "../components/modal";
import { toast } from "../components/toast";
import { appStore } from "../state/store";
import { escapeHtml } from "../utils/dom";
import { loginLocationMarkup } from "../utils/login-location-view";

type Row = Record<string, any>;
type Workspace = { items: Row[]; can_view_gps: boolean; active_count: number; limit: number; policy: Row; user: Row; users: Row[]; current_session_id: string };
const types = ["Laptop", "Desktop PC", "Mobile phone", "Tablet", "Other", "Custom label"];
const text = (value: unknown) => escapeHtml(String(value ?? "Unavailable"));
const date = (value: unknown) => value ? text(new Date(String(value)).toLocaleString()) : "—";

export async function devicesWorkspace(): Promise<HTMLElement> {
  const page = pageScaffold("Account security", "Devices & Sessions", "Manage active access, review pending requests and retain the complete device history.");
  page.classList.add("devices-workspace");
  const body = page.querySelector<HTMLElement>(".page-body")!;
  const params = new URLSearchParams(location.search);
  const privileged = appStore.state.user?.role_id === "superadmin";
  let target = params.get("user_id") || String(appStore.state.user?._id || "");
  if (!privileged) target = String(appStore.state.user?._id || "");
  let tab = params.get("tab") || "active";
  let state: Workspace;
  const load = async () => {
    state = await api<Workspace>(`/device-management?user_id=${encodeURIComponent(target)}`);
    render();
  };
  const action = async (device: Row, operation: string) => {
    const content = document.createElement("div");
    content.innerHTML = `<form><p>${text(operation[0].toUpperCase() + operation.slice(1))} access for <strong>${text(device.device_display_name || device.device_name)}</strong>?</p>${operation === "approve" ? `<p>Limit: ${state.limit} active device${state.limit === 1 ? "" : "s"}. Excess older sessions will be signed out.</p>` : ""}<label>Reason${["revoke", "reinstate"].includes(operation) ? " (required)" : " (optional)"}<textarea name="reason" maxlength="500" ${["revoke", "reinstate"].includes(operation) ? "required" : ""}></textarea></label><p role="alert" data-error></p><div class="modal-actions"><button type="button" class="button button-secondary" data-cancel>Cancel</button><button type="submit" class="button button-primary">Confirm ${text(operation)}</button></div></form>`;
    const modal = openModal("Confirm device decision", content);
    content.querySelector("[data-cancel]")!.addEventListener("click", () => modal.close());
    content.querySelector("form")!.addEventListener("submit", async event => {
      event.preventDefault();
      const submit = content.querySelector<HTMLButtonElement>('[type="submit"]')!;
      submit.disabled = true;
      try {
        await api(`/device-management/${encodeURIComponent(target)}/${encodeURIComponent(device.device_id)}/decision`, jsonBody({ action: operation, approval_id: device.approval_request_id, reason: new FormData(event.currentTarget as HTMLFormElement).get("reason") }));
        modal.close(); await load(); toast("Device decision recorded");
      } catch (error) { content.querySelector("[data-error]")!.textContent = error instanceof Error ? error.message : "Decision failed"; submit.disabled = false; }
    });
  };
  const detail = (device: Row) => {
    const content = document.createElement("div");
    content.className = "device-detail";
    content.innerHTML = `<dl><dt>Employee</dt><dd>${text(state.user.name)}<small>${text(state.user.email)}</small></dd><dt>Device description</dt><dd>${text(device.device_display_name || device.device_name)} · ${text(device.declared_device_type || "Other")}<small>User-provided description; browser fingerprint is not hardware identity.</small></dd><dt>Browser / OS</dt><dd>${text(device.browser_name)} ${text(device.browser_version)} / ${text(device.os_name)}</dd><dt>Current public IP</dt><dd>${text(device.public_ip)}</dd><dt>Approximate IP location</dt><dd>${text(device.location?.label)}</dd><dt>Registered</dt><dd>${date(device.registered_at)}</dd><dt>Request time</dt><dd>${date(device.last_login_at)}</dd><dt>Approval status</dt><dd>${text(device.device_status)}</dd></dl>${state.can_view_gps ? loginLocationMarkup(device.location_report) : ""}<div class="modal-actions" data-decisions></div><details><summary>Login events and session history</summary>${(device.login_events || []).map((event: Row) => `<article><strong>${date(event.login_timestamp || event.created_at)}</strong><p>IP at this event: ${text(event.ip_address)} · Decision: ${text(event.approval_result)}</p>${state.can_view_gps ? loginLocationMarkup(event.location_report) : ""}</article>`).join("")}${(device.session_history || []).map((row: Row) => `<p>${text(row.state)} · ${date(row.created_at)} → ${date(row.ended_at || row.expires_at)} · ${text(row.end_reason || "Session expiry")} ${row.replacement_device_id ? `· Replacement device: ${text(row.replacement_device_id)}` : ""}</p>`).join("")}${(device.history || []).map((row: Row) => `<p>${date(row.timestamp)} · ${text(row.action)} · ${text(row.reason || "")}${row.action === "DEVICE_LOGIN_ATTEMPT" ? ` · IP at this event: ${text(row.ip_address)} · ${text(row.browser_name)} / ${text(row.os_name)}` : ""} · Administrator: ${text(row.actor_user_id || "System")}</p>`).join("")}</details>`;
    const modal = openModal("Device access details", content, "wide");
    if (privileged && target !== appStore.state.user?._id) {
      const operations = device.device_status === "pending" ? ["approve", "deny"] : device.device_status === "approved" ? ["revoke"] : ["reinstate"];
      for (const operation of operations) {
        const button = document.createElement("button"); button.type = "button"; button.className = "button button-secondary"; button.textContent = operation[0].toUpperCase() + operation.slice(1);
        button.addEventListener("click", () => { modal.close(); void action(device, operation); });
        content.querySelector("[data-decisions]")!.append(button);
      }
    }
  };
  const render = () => {
    body.innerHTML = `<section class="panel device-overview"><div><span class="eyebrow">${text(state.user.name)}</span><h2>${state.active_count} / ${state.limit} active devices</h2><p>Pending, logged-out, expired, denied and revoked sessions do not use a device slot.</p></div><div>${privileged ? `<label>User<select data-user>${state.users.map(user => `<option value="${text(user._id)}" ${user._id === target ? "selected" : ""}>${text(user.name)} — ${text(user.email)}</option>`).join("")}</select></label>` : ""}<button class="button button-secondary" data-refresh>Refresh</button><button class="button button-secondary" data-history>Device history</button></div></section><nav class="device-tabs" aria-label="Device sections">${[["active", "Active Devices"], ["pending", "Pending Approvals"], ["history", "Device History"], ["policy", "Device Policy"]].map(([key, label]) => `<button type="button" class="button ${tab === key ? "button-primary" : "button-secondary"}" data-tab="${key}" aria-pressed="${tab === key}">${label}</button>`).join("")}</nav><div data-workspace></div><p role="alert" data-error></p>`;
    const panel = body.querySelector<HTMLElement>("[data-workspace]")!;
    body.querySelector("[data-refresh]")!.addEventListener("click", () => void load().catch(showError));
    body.querySelector("[data-history]")!.addEventListener("click", () => { tab = "history"; render(); });
    body.querySelector<HTMLSelectElement>("[data-user]")?.addEventListener("change", event => { target = (event.currentTarget as HTMLSelectElement).value; void load().catch(showError); });
    body.querySelectorAll<HTMLButtonElement>("[data-tab]").forEach(button => button.addEventListener("click", () => { tab = button.dataset.tab!; render(); }));
    if (tab === "policy") {
      panel.innerHTML = `<section class="panel"><h2>Individual device policy</h2><p>Current stored limit: ${state.limit}. Every account has an independent limit from one to five; changing roles does not change it.</p><p>Superadmin devices are automatically approved. Only the first registered Admin device is automatically approved. Explicit denied or revoked credentials stay blocked.</p>${privileged && target !== appStore.state.user?._id ? `<form data-limit><label>Limit for ${text(state.user.name)}<select name="limit">${[1,2,3,4,5].map(value => `<option value="${value}" ${value === state.limit ? "selected" : ""}>${value}</option>`).join("")}</select></label><button class="button button-primary" type="submit">Review individual limit</button></form>` : "<p>Another authorized Superadmin can change this account’s limit.</p>"}</section>`;
      panel.querySelectorAll("form").forEach(form => form.addEventListener("submit", async event => {
        event.preventDefault();
        const data = new FormData(form); const changes: Row = { confirmed: true };
        changes.user_id = target; changes.device_limit = Number(data.get("limit"));
        if (!window.confirm("Apply this individual limit? Any excess older active sessions will be signed out. Device history will be retained.")) return;
        try { await api("/device-management/policy", jsonBody(changes)); await load(); toast("Device policy updated"); } catch (error) { showError(error); }
      }));
      return;
    }
    const rows = state.items.filter(device => tab === "active" ? device.active : tab === "pending" ? device.device_status === "pending" : true);
    panel.innerHTML = `${tab === "history" ? `<form class="panel device-filters"><label>Browser<input name="browser" placeholder="Chrome"></label><label>Device type<select name="type"><option value="">All</option>${types.map(type => `<option>${type}</option>`).join("")}</select></label><label>Status / decision<select name="status"><option value="">All</option>${["approved", "pending", "denied", "revoked", "logged_out", "expired"].map(status => `<option>${status}</option>`).join("")}</select></label><label>Public IP at login<input name="ip"></label><label>From<input name="from" type="date"></label><label>Through<input name="through" type="date"></label></form>` : ""}<div class="panel data-table"><table><thead><tr><th>Device</th><th>Browser / OS</th><th>Public IP</th><th>Status</th><th>Last login</th><th>Actions</th></tr></thead><tbody>${rows.map(device => `<tr data-row="${text(device.device_id)}"><td><strong>${text(device.device_display_name || device.device_name)}</strong><small>${text(device.declared_device_type || "Other")}${device.current_session ? " · This device" : ""}</small></td><td>${text(device.browser_name)}<small>${text(device.os_name)}</small></td><td>${text(device.public_ip)}</td><td>${text(device.device_status)}<small>${device.active ? "Active session" : "No active session"}</small></td><td>${date(device.last_login_at)}</td><td><div class="table-actions"><button class="button button-secondary" data-detail="${text(device.device_id)}">${tab === "pending" ? "Review request" : "Details"}</button><button class="button button-secondary" data-label="${text(device.device_id)}">Rename</button>${device.active ? `<button class="button button-secondary" data-signout="${text(device.device_id)}">Sign out</button>` : ""}</div></td></tr>`).join("")}</tbody></table>${rows.length ? "" : '<p class="device-empty">No devices in this section.</p>'}</div>${tab === "active" && rows.length ? '<button class="button button-danger" data-signout-all>Sign out all sessions</button>' : ""}`;
    panel.querySelectorAll<HTMLButtonElement>("[data-detail]").forEach(button => button.addEventListener("click", () => detail(rows.find(row => row.device_id === button.dataset.detail)!)));
    panel.querySelectorAll<HTMLButtonElement>("[data-label]").forEach(button => button.addEventListener("click", () => {
      const device = rows.find(row => row.device_id === button.dataset.label)!;
      const content = document.createElement("div"); content.innerHTML = `<form><label>Device name<input name="name" maxlength="80" value="${text(device.device_display_name || "")}"></label><label>Declared type<select name="type">${types.map(type => `<option ${device.declared_device_type === type ? "selected" : ""}>${type}</option>`).join("")}</select></label><p>User-provided description; approval and identity stay unchanged.</p><p data-error role="alert"></p><button type="submit" class="button button-primary">Save label</button></form>`;
      const modal = openModal("Name this device", content);
      content.querySelector("form")!.addEventListener("submit", async event => {
        event.preventDefault(); const data = new FormData(event.currentTarget as HTMLFormElement);
        try { await api(`/device-management/${encodeURIComponent(target)}/${encodeURIComponent(device.device_id)}/label`, patchBody({ device_display_name: data.get("name"), declared_device_type: data.get("type") })); modal.close(); await load(); } catch (error) { content.querySelector("[data-error]")!.textContent = error instanceof Error ? error.message : "Update failed"; }
      });
    }));
    const signout = async (device?: Row) => {
      if (!window.confirm(device?.current_session ? "Sign out this device now? You will return to the login page." : device ? "Sign out this device's active sessions?" : "Sign out all sessions, including this device if selected?")) return;
      try {
        if (device) for (const row of device.sessions) await api(`/device-management/${encodeURIComponent(target)}/sessions/revoke`, jsonBody({ session_id: row._id }));
        else await api(`/device-management/${encodeURIComponent(target)}/sessions/revoke`, jsonBody({ all: true, confirmed: true }));
        await load();
      } catch (error) { showError(error); }
    };
    panel.querySelectorAll<HTMLButtonElement>("[data-signout]").forEach(button => button.addEventListener("click", () => void signout(rows.find(row => row.device_id === button.dataset.signout))));
    panel.querySelector("[data-signout-all]")?.addEventListener("click", () => void signout());
    panel.querySelector(".device-filters")?.addEventListener("input", event => {
      const filters = new FormData(event.currentTarget as HTMLFormElement);
      panel.querySelectorAll<HTMLTableRowElement>("[data-row]").forEach(tr => {
        const device = rows.find(row => row.device_id === tr.dataset.row)!;
        const status = String(filters.get("status") || "");
        const events = [...(device.login_events || []), ...(device.history || []).filter((row: Row) => row.action === "DEVICE_LOGIN_ATTEMPT").map((row: Row) => ({ ...row, login_timestamp: row.timestamp }))];
        const eventMatches = events.some((row: Row) => {
          const at = String(row.login_timestamp || row.created_at || "").slice(0, 10);
          return (!filters.get("ip") || String(row.ip_address || "").includes(String(filters.get("ip"))))
            && (!filters.get("from") || at >= String(filters.get("from"))) && (!filters.get("through") || at <= String(filters.get("through")));
        });
        const historical = (device.session_history || []).some((row: Row) => row.state === status || (status === "expired" && new Date(row.expires_at).getTime() <= Date.now()));
        const browserTerm = String(filters.get("browser") || "").toLowerCase();
        tr.hidden = !(String(device.browser_name).toLowerCase().includes(browserTerm) || events.some((row: Row) => String(row.browser_name || "").toLowerCase().includes(browserTerm)))
          || Boolean(filters.get("type") && device.declared_device_type !== filters.get("type") && !events.some((row: Row) => row.declared_device_type === filters.get("type")))
          || Boolean(status && device.device_status !== status && !historical && !events.some((row: Row) => row.approval_result === status) && !(device.history || []).some((row: Row) => row.new_status === status))
          || Boolean((filters.get("ip") || filters.get("from") || filters.get("through")) && !eventMatches);
      });
    });
  };
  const showError = (error: unknown) => { const node = body.querySelector("[data-error]"); if (node) node.textContent = error instanceof Error ? error.message : "Device workspace unavailable"; };
  try {
    await load();
    const requested = state!.items.find(device => device.device_id === params.get("device_id"));
    if (requested) detail(requested);
    const refreshTimer = window.setInterval(() => {
      if (!page.isConnected) { window.clearInterval(refreshTimer); return; }
      if (!document.hidden && tab === "pending" && !document.querySelector("dialog[open]")) void load().catch(showError);
    }, 15000);
  } catch (error) { body.textContent = error instanceof Error ? error.message : "Device workspace unavailable"; }
  return page;
}
