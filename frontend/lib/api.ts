
const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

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
  result?: {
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

async function request<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    cache: "no-store",
  });

  if (!response.ok) {
    throw new Error(`API request failed (${response.status})`);
  }

  return response.json();
}

export async function checkHealth() {
  try {
    const response = await fetch(`${API_URL}/`, {
      cache: "no-store",
    });

    return response.ok;
  } catch {
    return false;
  }
}

export async function askAnalyst(
  question: string
): Promise<QueryResponse> {
  const response = await fetch(`${API_URL}/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ question }),
    cache: "no-store",
  });

  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || `Query failed (${response.status})`);
  }

  return response.json();
}

export async function getDashboardSummary() {
  return request<Record<string, unknown>>("/dashboard/summary");
}

export async function getRevenueTrend() {
  return request<Record<string, unknown>>("/dashboard/revenue-trend");
}

export async function getTopProducts() {
  return request<Record<string, unknown>>("/dashboard/top-products?limit=5");
}

export async function getOrderAnalytics() {
  return request<Record<string, unknown>>("/dashboard/order-analytics");
}

export async function getRefundAnalytics() {
  return request<Record<string, unknown>>("/dashboard/refund-analytics");
}

export type UploadedColumn = {
  name: string;
  type: string;
};

export type UploadCsvResponse = {
  status: string;
  schema: string;
  table_name: string;
  rows_imported: number;
  columns: UploadedColumn[];
};

export type UploadedDataset = {
  table_name: string;
  schema: string;
  row_count: number;
  columns: UploadedColumn[];
};

export async function uploadCsvFile(
  file: File,
  tableName?: string
): Promise<UploadCsvResponse> {
  const formData = new FormData();
  formData.append("file", file);

  if (tableName && tableName.trim()) {
    formData.append("table_name", tableName.trim());
  }

  const response = await fetch(`${API_URL}/upload-csv`, {
    method: "POST",
    body: formData,
    cache: "no-store",
  });

  if (!response.ok) {
    let detail = `Upload failed (${response.status})`;
    const rawText = await response.text();
    try {
      const data = JSON.parse(rawText);
      if (data?.detail) {
        detail = String(data.detail);
      } else if (rawText) {
        detail = rawText;
      }
    } catch {
      if (rawText) detail = rawText;
    }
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
