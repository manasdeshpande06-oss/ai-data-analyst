const API_URL = "/api";

let _memoryCsrfToken: string | null = null;
let _refreshInFlight: Promise<boolean> | null = null;

export class AuthRequiredError extends Error {
  constructor(message = "Authentication required.") {
    super(message);
    this.name = "AuthRequiredError";
  }
}

export class BackendUnavailableError extends Error {
  constructor(message = "Backend service is temporarily unavailable.") {
    super(message);
    this.name = "BackendUnavailableError";
  }
}

export type AuthUser = {
  user_id: string;
  name: string;
  email: string;
  role: string;
  is_demo?: boolean;
  created_at?: string | null;
  csrf_token?: string;
};

export type DemoStatus = {
  is_demo_user: boolean;
  demo_available: boolean;
  can_restore_demo: boolean;
};

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${escaped}=([^;]*)`));
  return match?.[1] ? decodeURIComponent(match[1]) : null;
}

function getCsrfToken(): string {
  return readCookie("ai_analyst_csrf") || _memoryCsrfToken || "";
}

function rememberCsrf(user?: AuthUser | null) {
  if (user?.csrf_token) {
    _memoryCsrfToken = user.csrf_token;
  }
}

async function parseErrorDetail(response: Response, fallback: string): Promise<string> {
  try {
    const raw = await response.text();
    if (!raw) return fallback;
    try {
      const parsed = JSON.parse(raw);
      if (parsed?.detail) return String(parsed.detail);
      if (parsed?.message) return String(parsed.message);
    } catch {
      return raw;
    }
    return raw;
  } catch {
    return fallback;
  }
}

async function tryRefreshSession(): Promise<boolean> {
  if (_refreshInFlight) {
    return _refreshInFlight;
  }
  _refreshInFlight = (async () => {
    try {
      const csrf = getCsrfToken();
      if (!csrf) return false;
      const res = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          "X-CSRF-Token": csrf,
        },
        cache: "no-store",
      });
      if (!res.ok) return false;
      const data = await res.json();
      rememberCsrf(data?.user);
      return Boolean(data?.authenticated);
    } catch {
      return false;
    } finally {
      _refreshInFlight = null;
    }
  })();
  return _refreshInFlight;
}

const DEFAULT_TIMEOUT_MS = 30_000;
const LONG_TIMEOUT_MS = 180_000;
const TRANSIENT_STATUSES = new Set([502, 503, 504]);

function combineSignals(timeoutMs: number, externalSignal?: AbortSignal): {
  signal: AbortSignal;
  cleanup: () => void;
} {
  const controller = new AbortController();
  const timer = setTimeout(() => {
    controller.abort(new DOMException("Request timed out", "TimeoutError"));
  }, timeoutMs);

  const onExternalAbort = () => {
    controller.abort(externalSignal?.reason);
  };

  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort(externalSignal.reason);
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  return {
    signal: controller.signal,
    cleanup: () => {
      clearTimeout(timer);
      externalSignal?.removeEventListener("abort", onExternalAbort);
    },
  };
}

async function fetchWithTimeout(
  url: string,
  init: RequestInit,
  timeoutMs: number,
  externalSignal?: AbortSignal
): Promise<Response> {
  const { signal, cleanup } = combineSignals(timeoutMs, externalSignal);
  try {
    return await fetch(url, { ...init, signal });
  } catch (err) {
    if (externalSignal?.aborted) {
      throw err;
    }
    const errName = err instanceof Error ? err.name : "";
    if (errName === "TimeoutError" || errName === "AbortError") {
      throw new BackendUnavailableError("Request timed out while waiting for the server.");
    }
    throw new BackendUnavailableError("Unable to reach the backend service.");
  } finally {
    cleanup();
  }
}

async function apiFetch(
  path: string,
  init: RequestInit = {},
  allowRefresh = true,
  timeoutMs = DEFAULT_TIMEOUT_MS
): Promise<Response> {
  const method = (init.method || "GET").toUpperCase();
  const externalSignal = init.signal ?? undefined;
  const headers = new Headers(init.headers || {});
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    const csrf = getCsrfToken();
    if (csrf && !headers.has("X-CSRF-Token")) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const doAttempt = () =>
    fetchWithTimeout(
      `${API_URL}${path}`,
      {
        ...init,
        headers,
        credentials: "include",
        cache: "no-store",
      },
      timeoutMs,
      externalSignal
    );

  let response: Response;
  try {
    response = await doAttempt();
    if (method === "GET" && TRANSIENT_STATUSES.has(response.status)) {
      await new Promise((resolve) => setTimeout(resolve, 350));
      response = await doAttempt();
    }
  } catch (err) {
    if (method === "GET" && !externalSignal?.aborted) {
      await new Promise((resolve) => setTimeout(resolve, 350));
      response = await doAttempt();
    } else {
      throw err;
    }
  }

  if (response.status === 401 && allowRefresh && !path.startsWith("/auth/")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      const retryHeaders = new Headers(init.headers || {});
      if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
        const csrf = getCsrfToken();
        if (csrf) retryHeaders.set("X-CSRF-Token", csrf);
      }
      return fetchWithTimeout(
        `${API_URL}${path}`,
        {
          ...init,
          headers: retryHeaders,
          credentials: "include",
          cache: "no-store",
        },
        timeoutMs,
        externalSignal
      );
    }
  }

  return response;
}

export type QueryResponse = {
  question?: string;
  intent?: "DATA" | "DOCUMENT" | "HYBRID" | "AMBIGUOUS" | string;
  classification?: {
    intent?: string;
    confidence?: number;
    method?: string;
    reason?: string;
  };
  answer?: string;
  message?: string;
  candidate_tables?: string[];
  result?: {
    error?: string;
    sql?: string;
    columns?: string[];
    rows?: unknown[][];
    insights?: string[] | string;
    answer?: string;
    chart?: unknown;
    chart_json?: unknown;
    final_answer?: string;
    document_answer?: string;
    data_result?: {
      sql?: string;
      columns?: string[];
      rows?: unknown[][];
    };
  };
};

export type UploadedColumn = {
  name: string;
  type: string;
};

export type UploadCsvResponse = {
  status: string;
  dataset_id?: string;
  display_name?: string;
  schema: string;
  table_name: string;
  rows_imported: number;
  columns: UploadedColumn[];
};

export type UploadedDataset = {
  id?: string;
  dataset_id?: string;
  name?: string;
  table_name: string;
  schema: string;
  row_count: number;
  columns: UploadedColumn[];
};

export type DashboardDataset = {
  id: string;
  dataset_id?: string;
  name: string;
  table_name: string | null;
  schema: string;
  type: "ecommerce" | "uploaded";
  dataset_type?: string;
  row_count: number;
  table_count: number;
  columns: UploadedColumn[];
};

export type DynamicKpi = {
  label: string;
  value: unknown;
  format?: string;
  footnote?: string;
  highlight?: boolean;
};

export type ChartSeries = {
  title: string;
  subtitle?: string;
  metric_label?: string;
  rows: { label: string; value: number; count?: number }[];
};

export type TableSection = {
  title: string;
  subtitle?: string;
  columns: string[];
  rows: unknown[][];
};

export type ColumnStat = {
  column: string;
  type: string;
  non_null_count: number;
  distinct_count: number;
  min: unknown;
  avg: unknown;
  max: unknown;
};

export type DatasetOverviewResponse = {
  dataset: string;
  display_name: string;
  type: "ecommerce" | "uploaded";
  is_empty: boolean;
  row_count?: number;
  column_count?: number;
  columns?: UploadedColumn[];
  kpis?: DynamicKpi[];
  trend?: ChartSeries;
  primary_chart?: ChartSeries;
  primary_breakdown?: TableSection;
  secondary_breakdown?: TableSection;
  column_stats?: ColumnStat[];
  sample_records?: TableSection;
  suggested_questions?: string[];
  section_errors?: Record<string, string>;
  summary?: Record<string, unknown>;
  revenue_trend?: Record<string, unknown>[];
  top_products?: Record<string, unknown>[];
  order_analytics?: Record<string, unknown>[];
  refund_analytics?: Record<string, unknown>[];
};

export type DatasetInsightsResponse = {
  dataset: string;
  insights: string;
  facts?: Record<string, unknown>;
};

function datasetQuery(dataset?: string) {
  if (!dataset) return "";
  return `?dataset=${encodeURIComponent(dataset)}`;
}

async function request<T>(path: string): Promise<T> {
  const response = await apiFetch(path);

  if (response.status === 401) {
    throw new AuthRequiredError();
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(
      response,
      `API request failed (${response.status})`
    );
    throw new Error(detail);
  }

  return response.json();
}

export async function getCurrentUser(): Promise<AuthUser | null> {
  let response = await apiFetch("/auth/me", {}, false);
  if (response.status === 401) {
    const refreshed = await tryRefreshSession();
    if (!refreshed) return null;
    response = await apiFetch("/auth/me", {}, false);
  }
  if (response.status === 401 || response.status === 403) {
    return null;
  }
  if (!response.ok) {
    const detail = await parseErrorDetail(
      response,
      "Unable to verify session because the backend is temporarily unavailable."
    );
    throw new BackendUnavailableError(detail);
  }
  const data = await response.json();
  rememberCsrf(data?.user);
  return data?.user || null;
}

export async function registerUser(input: {
  name: string;
  email: string;
  password: string;
  confirm_password: string;
}): Promise<AuthUser> {
  const response = await fetch(`${API_URL}/auth/register`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response, "Registration failed."));
  }
  const data = await response.json();
  rememberCsrf(data?.user);
  return data.user;
}

export async function loginUser(input: {
  email: string;
  password: string;
}): Promise<AuthUser> {
  const response = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
    cache: "no-store",
  });
  if (!response.ok) {
    throw new Error(await parseErrorDetail(response, "Invalid email or password."));
  }
  const data = await resJsonOrThrow(response);
  rememberCsrf(data?.user);
  return data.user;
}

async function resJsonOrThrow(response: Response) {
  return response.json();
}

export async function loginDemoAccount(): Promise<AuthUser> {
  const response = await fetchWithTimeout(
    `${API_URL}/auth/demo`,
    {
      method: "POST",
      credentials: "include",
      cache: "no-store",
    },
    DEFAULT_TIMEOUT_MS
  );
  if (!response.ok) {
    throw new Error(
      await parseErrorDetail(response, "Unable to start interactive demo session.")
    );
  }
  const data = await response.json();
  rememberCsrf(data?.user);
  return data.user;
}

export async function logoutUser(): Promise<void> {
  await apiFetch("/auth/logout", { method: "POST" }, false);
  _memoryCsrfToken = null;
}

export async function checkHealth() {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const response = await fetchWithTimeout(
        `${API_URL}`,
        {
          cache: "no-store",
          credentials: "include",
        },
        10_000
      );

      if (response.ok) return true;
    } catch {
      // Retry once after brief pause for cold starts
    }
    if (attempt === 0) {
      await new Promise((resolve) => setTimeout(resolve, 300));
    }
  }
  return false;
}

export async function askAnalyst(
  question: string,
  dataset?: string
): Promise<QueryResponse> {
  const response = await apiFetch(
    "/query",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        question,
        ...(dataset ? { dataset } : {}),
      }),
    },
    true,
    LONG_TIMEOUT_MS
  );

  if (response.status === 401) {
    throw new AuthRequiredError();
  }

  if (!response.ok) {
    const message = await parseErrorDetail(response, `Query failed (${response.status})`);
    throw new Error(message);
  }

  return response.json();
}

export type StreamCallbacks = {
  onPhase?: (phase: { phase: string; message?: string }) => void;
  onMetadata?: (partial: QueryResponse) => void;
  onToken?: (token: string) => void;
  onDone?: (finalResponse: QueryResponse) => void;
};

export async function askAnalystStream(
  question: string,
  dataset: string | undefined,
  callbacks: StreamCallbacks,
  signal?: AbortSignal
): Promise<QueryResponse> {
  const response = await apiFetch(
    "/query/stream",
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify({
        question,
        ...(dataset ? { dataset } : {}),
      }),
      ...(signal ? { signal } : {}),
    },
    true,
    LONG_TIMEOUT_MS
  );

  if (response.status === 401) {
    throw new AuthRequiredError();
  }

  if (!response.ok) {
    const message = await parseErrorDetail(response, `Stream failed (${response.status})`);
    throw new Error(message);
  }

  if (!response.body) {
    const fallback = await askAnalyst(question, dataset);
    callbacks.onDone?.(fallback);
    return fallback;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalPayload: QueryResponse | null = null;
  let lastMetadata: QueryResponse | null = null;
  let streamedTokens = "";

  const processBlock = (rawBlock: string) => {
    const lines = rawBlock.split(/\r?\n/);
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith(":")) continue;
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    const dataStr = dataLines.join("\n");
    let parsed: any;
    try {
      parsed = JSON.parse(dataStr);
    } catch {
      return;
    }

    if (eventName === "phase") {
      callbacks.onPhase?.(parsed);
    } else if (eventName === "metadata") {
      lastMetadata = parsed;
      callbacks.onMetadata?.(parsed);
    } else if (eventName === "token") {
      const tok = typeof parsed?.token === "string" ? parsed.token : "";
      streamedTokens += tok;
      callbacks.onToken?.(tok);
    } else if (eventName === "done") {
      finalPayload = parsed;
      callbacks.onDone?.(parsed);
    } else if (eventName === "error") {
      throw new Error(parsed?.detail || "Streaming query failed.");
    }
  };

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      let separatorIdx = buffer.indexOf("\n\n");
      while (separatorIdx !== -1) {
        const block = buffer.slice(0, separatorIdx).trim();
        buffer = buffer.slice(separatorIdx + 2);
        if (block) processBlock(block);
        separatorIdx = buffer.indexOf("\n\n");
      }
    }

    if (buffer.trim()) {
      processBlock(buffer.trim());
    }
  } finally {
    reader.releaseLock();
  }

  if (!finalPayload) {
    const recovered = lastMetadata as QueryResponse | null;
    if (recovered && recovered.intent === "DATA" && recovered.result) {
      const partial: QueryResponse = {
        ...recovered,
        result: {
          ...recovered.result,
          insights: streamedTokens || "Response stream ended before insights finished.",
        },
      };
      callbacks.onDone?.(partial);
      return partial;
    }
    throw new Error("Stream ended unexpectedly before a final response was received.");
  }

  return finalPayload;
}

export async function getDashboardDatasets(): Promise<{
  datasets: DashboardDataset[];
  demo_status?: DemoStatus;
}> {
  return request<{ datasets: DashboardDataset[]; demo_status?: DemoStatus }>("/dashboard/datasets");
}

export async function deleteDemoDataset(): Promise<{
  status: string;
  dataset: string;
  message: string;
  demo_status?: DemoStatus;
}> {
  const response = await apiFetch("/dashboard/demo-dataset/delete", {
    method: "POST",
  });
  if (response.status === 401) {
    throw new AuthRequiredError();
  }
  if (!response.ok) {
    throw new Error(
      await parseErrorDetail(response, "Unable to delete the demo dataset.")
    );
  }
  return response.json();
}

export async function restoreDemoDataset(): Promise<{
  status: string;
  dataset: string;
  message: string;
  demo_status?: DemoStatus;
}> {
  const response = await apiFetch("/dashboard/demo-dataset/restore", {
    method: "POST",
  });
  if (response.status === 401) {
    throw new AuthRequiredError();
  }
  if (!response.ok) {
    throw new Error(
      await parseErrorDetail(response, "Unable to restore the demo dataset.")
    );
  }
  return response.json();
}

export async function deleteUploadedDataset(datasetId: string): Promise<{
  status: string;
  dataset_id: string;
  display_name: string;
  table_name: string;
  message: string;
}> {
  const response = await apiFetch(
    `/dashboard/datasets/${encodeURIComponent(datasetId)}`,
    { method: "DELETE" }
  );
  if (response.status === 401) {
    throw new AuthRequiredError();
  }
  if (!response.ok) {
    throw new Error(
      await parseErrorDetail(response, "Unable to delete the dataset.")
    );
  }
  return response.json();
}

export async function getDatasetOverview(
  dataset?: string
): Promise<DatasetOverviewResponse> {
  return request<DatasetOverviewResponse>(
    `/dashboard/dataset-overview${datasetQuery(dataset)}`
  );
}

export async function getDatasetInsights(
  dataset?: string
): Promise<DatasetInsightsResponse> {
  return request<DatasetInsightsResponse>(
    `/dashboard/dataset-insights${datasetQuery(dataset)}`
  );
}

export async function getDashboardSummary(dataset?: string) {
  return request<Record<string, unknown>>(
    `/dashboard/summary${datasetQuery(dataset)}`
  );
}

export async function getRevenueTrend(dataset?: string) {
  return request<Record<string, unknown>[]>(
    `/dashboard/revenue-trend${datasetQuery(dataset)}`
  );
}

export async function getTopProducts(dataset?: string) {
  const params = new URLSearchParams({ limit: "5" });
  if (dataset) params.set("dataset", dataset);
  return request<Record<string, unknown>[]>(
    `/dashboard/top-products?${params.toString()}`
  );
}

export async function getOrderAnalytics(dataset?: string) {
  return request<Record<string, unknown>[]>(
    `/dashboard/order-analytics${datasetQuery(dataset)}`
  );
}

export async function getRefundAnalytics(dataset?: string) {
  return request<Record<string, unknown>[]>(
    `/dashboard/refund-analytics${datasetQuery(dataset)}`
  );
}

export async function uploadCsvFile(
  file: File,
  tableName?: string
): Promise<UploadCsvResponse> {
  const formData = new FormData();
  formData.append("file", file);

  if (tableName && tableName.trim()) {
    formData.append("table_name", tableName.trim());
  }

  const response = await apiFetch(
    "/upload-csv",
    {
      method: "POST",
      body: formData,
    },
    true,
    LONG_TIMEOUT_MS
  );

  if (response.status === 401) {
    throw new AuthRequiredError();
  }

  if (!response.ok) {
    const detail = await parseErrorDetail(response, `Upload failed (${response.status})`);
    throw new Error(detail);
  }

  return response.json();
}

export async function getUploadedTables(): Promise<{
  datasets: UploadedDataset[];
}> {
  return request<{ datasets: UploadedDataset[] }>("/uploaded-tables");
}

export async function getSystemInfo() {
  return request<Record<string, unknown>>("/system/info");
}

export { API_URL };
