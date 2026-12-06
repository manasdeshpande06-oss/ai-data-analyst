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

export type DashboardDataset = {
  id: string;
  name: string;
  table_name: string | null;
  schema: string;
  type: "ecommerce" | "uploaded";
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
  question: string,
  dataset?: string
): Promise<QueryResponse> {
  const response = await fetch(`${API_URL}/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      question,
      ...(dataset ? { dataset } : {}),
    }),
    cache: "no-store",
  });

  if (!response.ok) {
    const message = await response.text();
    throw new Error(message || `Query failed (${response.status})`);
  }

  return response.json();
}

export async function getDashboardDatasets(): Promise<{
  datasets: DashboardDataset[];
}> {
  return request<{ datasets: DashboardDataset[] }>("/dashboard/datasets");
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
