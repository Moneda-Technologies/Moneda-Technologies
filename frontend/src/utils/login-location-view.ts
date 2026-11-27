import { escapeHtml } from "./dom";

/** Only pass server-authorized administrator reports to this renderer. */
export function loginLocationMarkup(value: unknown): string {
  if (!value || typeof value !== "object") return '<small>GPS report: unavailable or outside the retention period</small>';
  const event = value as Record<string, unknown>;
  const latitude = event.latitude;
  const longitude = event.longitude;
  if (typeof latitude !== "number" || typeof longitude !== "number" || !Number.isFinite(latitude) || !Number.isFinite(longitude)
      || latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180) return '<small>GPS report: unavailable</small>';
  const map = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(`${latitude},${longitude}`)}`;
  return `<span class="login-location-report"><small>GPS (reported by browser): ${latitude}, ${longitude}</small><small>Accuracy: ${escapeHtml(String(event.accuracy_meters ?? "Unavailable"))} metres</small><small>Address: ${escapeHtml(String(event.location_address || "Unavailable"))}</small><small>Browser: ${escapeHtml(String(event.browser_name || "Unknown"))} ${escapeHtml(String(event.browser_version || ""))} · OS: ${escapeHtml(String(event.os_name || "Unknown"))} ${escapeHtml(String(event.os_version || ""))} · Device: ${escapeHtml(String(event.device_type || "Unknown"))}</small><small>Login result: ${escapeHtml(String(event.status || "Unknown"))}${event.approval_result ? ` · Approval decision: ${escapeHtml(String(event.approval_result))}` : ""}</small><a href="${escapeHtml(map)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">View on Map</a></span>`;
}
