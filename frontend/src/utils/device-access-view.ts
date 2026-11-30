export interface DeviceAccessViewState {
  device_status: string;
  application_access: boolean;
  denial_reason?: string | null;
  revoke_reason?: string | null;
  reinstated_at?: string;
  access_reason?: string | null;
}

export function deviceAccessView(status: DeviceAccessViewState): { heading: string; message: string } {
  if (status.access_reason === "device_not_found") return {
    heading: "Device registration unavailable",
    message: "This session could not be matched to your device record. Sign out and sign in again. If the problem continues, contact your Moneda administrator.",
  };
  if (status.device_status === "denied") return {
    heading: "Device access denied",
    message: `This device was declined. Contact your Moneda administrator to review and reinstate it.${status.denial_reason ? ` Recorded reason: ${status.denial_reason}` : " No decision reason was recorded."}`,
  };
  if (status.device_status === "revoked") return {
    heading: "Device access revoked",
    message: `Access from this device was revoked. Contact your Moneda administrator to review and reinstate it.${status.revoke_reason ? ` Recorded reason: ${status.revoke_reason}` : " No revocation reason was recorded."}`,
  };
  return {
    heading: "Device approval pending",
    message: status.reinstated_at
      ? "Your device was reinstated and is waiting for administrator approval."
      : "Your login was successful. This new device is waiting for administrator approval.",
  };
}
