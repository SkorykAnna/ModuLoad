export type Kind = 'parties' | 'locations' | 'equipment-profiles' | 'drivers' | 'vehicles';
export type Identity = {
  username: string; organization_id: string; organization_name: string; roles: string[]; csrf_token: string;
  all_facilities?: boolean; facility_ids?: string[]; password_change_required?: boolean;
  ui_theme?: 'LIGHT' | 'DARK' | 'SYSTEM'; full_name?: string | null; email?: string | null;
};
export type RecordData = {
  id: string; name: string; notes: string | null; active: boolean; origin: string;
  version: number; updated_at: string; roles?: string[]; kind?: string;
  city?: string | null; state?: string | null; timezone?: string | null; timezone_source?: string | null;
  address_line?: string | null; address_line2?: string | null; postal_code?: string | null; mappable?: boolean; latitude?: string | null; longitude?: string | null; geocode_status?: string; geocode_source?: string | null;
  nominal_length_in?: string | null; internal_length_in?: string | null;
  internal_width_in?: string | null; internal_height_in?: string | null;
  door_width_in?: string | null; door_height_in?: string | null; wheel_well_width_in?: string | null;
  floor_spots?: string | null; payload_lb?: string | null; gvwr_lb?: string | null; gcwr_lb?: string | null;
  category?: string; measurement_status?: string; measurement_source?: string | null; reviewed_on?: string | null;
  ownership?: string; carrier_party_id?: string | null; profile_id?: string | null;
  pay_type?: string | null; pay_rate?: string | null;
};
export type ResourceOption = { id: string; name: string; active: boolean };
export type Page = { items: RecordData[]; total: number; offset: number; limit: number };

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public fields: Record<string, string[]> = {}) {
    super(message);
  }
}

/** A change that now waits for an admin (HTTP 202, ADR 0022). Nothing was saved yet. */
export class ApprovalRequested extends ApiError {
  constructor(message: string, public requestId: string) {
    super(202, 'APPROVAL_REQUESTED', message);
  }
}

export async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      ...options, credentials: 'same-origin', cache: 'no-store',
      signal: options.signal ?? AbortSignal.timeout(10000),
      headers: { 'Content-Type': 'application/json', ...options.headers },
    });
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, 'CONNECTION_FAILED', 'Cannot reach ModuLoad. Check the local server and retry.');
  }
  if (response.status === 204) return undefined as T;
  const body = await response.json();
  if (response.status === 202 && body.code === 'APPROVAL_REQUESTED') {
    window.dispatchEvent(new CustomEvent('moduload:approval-requested', { detail: body.change_request_id }));
    throw new ApprovalRequested(body.message ?? 'Sent to an admin for approval.', body.change_request_id ?? '');
  }
  if (!response.ok) throw new ApiError(response.status, body.code ?? 'REQUEST_FAILED', body.message ?? 'The request failed.', body.field_errors ?? {});
  return body as T;
}

export function errorMessage(error: unknown): string {
  // A queued change is not an error; the app shows its own notice (ADR 0022).
  if (error instanceof ApprovalRequested) return '';
  if (error instanceof ApiError) {
    const details = Object.entries(error.fields).map(([field, messages]) => `${field.replace('body.', '')}: ${messages.join(' ')}`).join(' ');
    return `${error.message} ${details}`.trim();
  }
  return 'Something went wrong. Please retry.';
}

export function actionHeaders(identity: Identity, key?: string): Record<string, string> {
  return { 'X-CSRF-Token': identity.csrf_token, ...(key ? { 'Idempotency-Key': key } : {}) };
}
