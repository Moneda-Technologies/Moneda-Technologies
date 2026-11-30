const POLICY_VERSION = "2026-11-27";

type LocationPermission = PermissionState | "unsupported" | "unknown";
type PermissionObservation = { status?: PermissionStatus; state: LocationPermission; busy: boolean };
const permissions = new WeakMap<HTMLElement, PermissionObservation>();
const BLOCKED = "Location access is blocked. Enable Location permission in Chrome Site Settings and retry.";
const CHROME_HELP = "For localhost, open the site controls beside http://localhost:3005 and set Location to Ask or Allow. For production, do this for https://calculator.monedatechnologies.com. Reload that tab after changing the setting. If it already says Ask, check Chrome Settings > Privacy and security > Site settings > Location, OS Location services and desktop-app access, and organization policies.";

function observation(section: HTMLElement): PermissionObservation {
  let value = permissions.get(section);
  if (!value) { value = { state: "unknown", busy: false }; permissions.set(section, value); }
  return value;
}

function permissionState(section: HTMLElement): LocationPermission {
  const value = observation(section);
  return value.status?.state ?? value.state;
}

function pageAllowsGeolocation(): boolean | undefined {
  const policyDocument = document as Document & {
    permissionsPolicy?: { allowsFeature: (name: string) => boolean };
    featurePolicy?: { allowsFeature: (name: string) => boolean };
  };
  const policy = policyDocument.permissionsPolicy ?? policyDocument.featurePolicy;
  try { return policy?.allowsFeature("geolocation"); } catch { return undefined; }
}

function showLocation(section: HTMLElement, message: string, failure = false): void {
  const status = section.querySelector<HTMLElement>("[data-location-status]");
  if (status) status.textContent = message;
  const help = section.querySelector<HTMLElement>("[data-location-help]");
  if (help) help.hidden = !failure;
  const retry = section.querySelector<HTMLButtonElement>("[data-location-retry]");
  if (retry) retry.hidden = !failure;
  const diagnostic = section.querySelector<HTMLElement>("[data-location-diagnostic]");
  if (diagnostic) {
    diagnostic.hidden = !failure;
    const allowed = pageAllowsGeolocation();
    diagnostic.textContent = `Browser permission: ${permissionState(section)}. Secure context: ${window.isSecureContext ? "yes" : "no"}. Page policy: ${allowed === false ? "blocked" : allowed === true ? "allowed" : "not exposed by this browser"}.`;
  }
}

export async function observeLocationPermission(section: HTMLElement): Promise<void> {
  const value = observation(section);
  if (!navigator.permissions?.query) { value.state = "unsupported"; return; }
  try {
    value.status = await navigator.permissions.query({ name: "geolocation" });
    value.state = value.status.state;
  } catch { value.state = "unsupported"; }
  // Observation alone never reports a denial or requests/collects location.
}

export interface LoginLocationReport {
  location_consent: true;
  consent_timestamp: string;
  consent_policy_version: string;
  latitude: number;
  longitude: number;
  accuracy_meters: number;
  location_timestamp: string;
  fingerprint: string;
  device_info: { user_agent: string; declared_device_type?: string; device_display_name?: string };
}

export function locationConsentSection(): HTMLElement {
  const section = document.createElement("section");
  section.className = "login-location-consent";
  section.innerHTML = `<label><input type="checkbox" data-location-consent required><span>I consent to sharing my device's current GPS location with Moneda Technologies during login for employee access security and login auditing.</span></label><p>A fresh location reading is required each time you sign in. Authorized administrators can view your reported coordinates, accuracy and login history, and receive a security email with a map link. Collection happens only during login. Browser-reported location and fingerprint are not proof of physical presence or hardware identity. Login location reports have limited retention under the company access policy.</p><small role="status" aria-live="polite" data-location-status></small><p data-location-help hidden>${CHROME_HELP}</p><small data-location-diagnostic hidden></small><button type="button" class="button button-secondary" data-location-retry hidden>Retry Location</button>`;
  void observeLocationPermission(section);
  const deviceFields = document.createElement("div");
  deviceFields.className = "device-registration-fields";
  deviceFields.innerHTML = `<p>Device description (used if this browser is new; this does not verify hardware identity).</p><label>Device type<select data-declared-device-type><option>Laptop</option><option>Desktop PC</option><option>Mobile phone</option><option>Tablet</option><option>Other</option><option>Custom label</option></select></label><label>Device name (optional)<input data-device-display-name maxlength="80" placeholder="Office Laptop"></label>`;
  section.append(deviceFields);
  section.querySelector<HTMLButtonElement>("[data-location-retry]")!.addEventListener("click", () => {
    // This is a separate, explicit location retry, never an authentication
    // request or a source of cached GPS for a later Sign in.
    if (permissionState(section) === "denied") {
      void observeLocationPermission(section).then(() => showLocation(section,
        permissionState(section) === "denied" ? BLOCKED : "Location permission changed. Click Retry Location or Sign in to request a fresh reading.", true));
      return;
    }
    void requestFreshPosition(section).then(() => showLocation(section,
      "Location verified. Click Sign in to obtain a fresh reading and authenticate.")).catch((error: unknown) =>
      showLocation(section, error instanceof Error ? error.message : "Location is unavailable.", true));
  });
  return section;
}

function requestFreshPosition(section: HTMLElement): Promise<GeolocationPosition> {
  const consent = section.querySelector<HTMLInputElement>("[data-location-consent]");
  const fail = (message: string) => { showLocation(section, message, true); return Promise.reject(new Error(message)); };
  if (!consent?.checked) return fail("Location consent is required for employee portal access.");
  if (!window.isSecureContext) return fail("Location requires HTTPS, or localhost for development. Open the secure Moneda site to sign in.");
  if (!navigator.geolocation) return fail("This browser does not support device location. Use a browser with location services to sign in.");
  const value = observation(section);
  if (pageAllowsGeolocation() === false) return fail("This page blocks geolocation through Permissions-Policy. Fully reload or reopen the login page after the server policy is corrected; changing Chrome's site permission alone cannot override this header.");
  if (permissionState(section) === "denied") return fail(BLOCKED);
  if (value.busy) return Promise.reject(new Error("A location request is already in progress."));
  value.busy = true;
  const retry = section.querySelector<HTMLButtonElement>("[data-location-retry]");
  if (retry) retry.disabled = true;
  showLocation(section, "Requesting your device location...");
  // Deliberately no await, permission query, import, or network request before
  // this call: prompt/Ask must reach the native API in the Sign in event stack.
  const pending = new Promise<GeolocationPosition>((resolve, reject) => {
    navigator.geolocation.getCurrentPosition(resolve, (error) => {
      const message = error.code === 1
        ? pageAllowsGeolocation() === false
          ? "This page or embedding frame blocks geolocation. Open Moneda directly and ask the administrator to check its Permissions-Policy."
          : permissionState(section) === "denied" ? BLOCKED
          : "Chrome did not grant this location request. If no popup appeared and the site says Ask, check OS Location services, desktop-app access, Chrome's global Location setting and organization policy, then retry."
        : error.code === 3 ? "GPS acquisition timed out. Enable accurate location and retry."
        : "GPS is unavailable. Check that OS Location services and location access for Chrome/desktop apps are enabled, then retry.";
      reject(new Error(message));
    }, { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 });
  });
  return pending.then((position) => {
    const { latitude, longitude, accuracy } = position.coords;
    if (![latitude, longitude, accuracy, position.timestamp].every(Number.isFinite)
        || latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180
        || accuracy < 0 || accuracy > 1000 || Date.now() - position.timestamp > 120000
        || position.timestamp - Date.now() > 30000) throw new Error("A fresh, accurate GPS reading is required. Enable accurate location and retry sign in.");
    if (!consent.checked || !section.isConnected) throw new Error("Location consent is required. Retry sign in.");
    showLocation(section, "Location verified. Continuing sign in...");
    return position;
  }).catch((error: unknown) => {
    showLocation(section, error instanceof Error ? error.message : "Location is unavailable.", true);
    throw error;
  }).finally(() => { value.busy = false; if (retry) retry.disabled = false; });
}

async function fingerprintId(): Promise<string> {
  const FingerprintJS = await import("@fingerprintjs/fingerprintjs");
  const agent = await FingerprintJS.load({ monitoring: false });
  return (await agent.get()).visitorId;
}

export async function collectLoginLocation(section: HTMLElement, identifyBrowser = fingerprintId): Promise<LoginLocationReport> {
  const consent = section.querySelector<HTMLInputElement>("[data-location-consent]");
  const status = section.querySelector<HTMLElement>("[data-location-status]");
  const consentTime = new Date().toISOString();
  const position = await requestFreshPosition(section);
  const { latitude, longitude, accuracy } = position.coords;
  if (status) status.textContent = "Identifying this browser…";
  let fingerprint: string;
  let fingerprintTimer: number | undefined;
  try {
    // Official OSS package bundled locally. No runtime CDN dependency or
    // fingerprint telemetry; no raw entropy components are submitted.
    fingerprint = await Promise.race([identifyBrowser(), new Promise<never>((_, reject) => {
      fingerprintTimer = window.setTimeout(() => reject(new Error("Browser identification timed out")), 10000);
    })]);
    if (!/^[a-f0-9]{32}$/.test(fingerprint)) throw new Error("Invalid fingerprint");
  } catch {
    throw new Error("Browser identification is unavailable. Reload this page and retry sign in.");
  } finally {
    if (fingerprintTimer !== undefined) window.clearTimeout(fingerprintTimer);
  }
  // If consent was withdrawn while a permission prompt was open, nothing is
  // sent. Every retry calls getCurrentPosition again; no cached GPS payload.
  if (!consent?.checked || !section.isConnected) throw new Error("Location consent is required. Retry sign in.");
  if (status) status.textContent = "Location verified. Continuing sign in...";
  return { location_consent: true, consent_timestamp: consentTime, consent_policy_version: POLICY_VERSION,
    latitude, longitude, accuracy_meters: accuracy, location_timestamp: new Date(position.timestamp).toISOString(),
    fingerprint, device_info: { user_agent: navigator.userAgent.slice(0, 1000),
      declared_device_type: section.querySelector<HTMLSelectElement>("[data-declared-device-type]")?.value || "Other",
      device_display_name: section.querySelector<HTMLInputElement>("[data-device-display-name]")?.value?.trim() || "" } };
}
