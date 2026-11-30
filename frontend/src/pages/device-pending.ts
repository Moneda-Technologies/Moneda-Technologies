import { authApi } from "../api";
import { ApiError } from "../api/client";
import { logout } from "../auth/logout";
import { refreshIcons } from "../components/icons";
import { escapeHtml } from "../utils/dom";
import { deviceAccessView } from "../utils/device-access-view";

export function devicePendingPage(config: { brand_name: string; brand_logo_path: string }, onApproved: () => Promise<void>): HTMLElement {
  const root = document.createElement("main");
  root.className = "device-pending-page";
  root.innerHTML = `<section class="device-pending-card"><img src="${escapeHtml(config.brand_logo_path)}" alt="${escapeHtml(config.brand_name)}"><span class="eyebrow">Secure access</span><h1 data-device-heading>Device approval pending</h1><p data-device-message>Your login was successful, but this device is waiting for administrator approval.</p><p class="device-pending-status" data-device-status>Waiting for approval...</p><button type="button" class="button button-primary" data-signout>Sign out</button></section>`;
  let timer: number | undefined;
  const check = async () => {
    try {
      const status = await authApi.deviceAccess();
      if (status.application_access === true) { if (timer) window.clearInterval(timer); await onApproved(); return; }
      const view = deviceAccessView(status);
      const heading = root.querySelector<HTMLElement>("[data-device-heading]");
      if (heading) heading.textContent = view.heading;
      const message = root.querySelector<HTMLElement>("[data-device-message]");
      if (message) message.textContent = view.message;
      const node = root.querySelector<HTMLElement>("[data-device-status]");
      if (node) node.textContent = `Last checked: ${new Date().toLocaleTimeString()}`;
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        if (timer) window.clearInterval(timer);
        root.querySelector<HTMLElement>("[data-device-heading]")!.textContent = "Access session ended";
        root.querySelector<HTMLElement>("[data-device-message]")!.textContent = "This session expired, was revoked or was replaced by another sign-in. Sign in again for the current device decision.";
        root.querySelector<HTMLElement>("[data-signout]")!.textContent = "Return to sign in";
        root.querySelector<HTMLElement>("[data-device-status]")!.textContent = "Fresh credentials and GPS consent are required to sign in again.";
        return;
      }
      const node = root.querySelector<HTMLElement>("[data-device-status]");
      if (node) node.textContent = "Status could not be refreshed. Retrying shortly.";
    }
  };
  root.querySelector("[data-signout]")?.addEventListener("click", () => { if (timer) window.clearInterval(timer); void logout(); });
  timer = window.setInterval(() => void check(), 12000);
  void check();
  refreshIcons(root);
  return root;
}
