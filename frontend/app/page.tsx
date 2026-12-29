
"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  Activity,
  ArrowDownRight,
  BarChart3,
  ChevronDown,
  Database,
  LayoutDashboard,
  Loader2,
  LogOut,
  RefreshCw,
  RotateCcw,
  Search,
  Settings2,
  Sparkles,
  Table2,
  Trash2,
  TrendingUp,
  Upload,
  WifiOff,
  Workflow,
} from "lucide-react";

import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import {
  API_URL,
  askAnalyst,
  askAnalystStream,
  AuthRequiredError,
  type AuthUser,
  BackendUnavailableError,
  checkHealth,
  type DashboardDataset,
  type DatasetOverviewResponse,
  deleteDemoDataset,
  deleteUploadedDataset,
  type DemoStatus,
  getCurrentUser,
  getDashboardDatasets,
  getDashboardSummary,
  getDatasetInsights,
  getDatasetOverview,
  getOrderAnalytics,
  getRefundAnalytics,
  getRevenueTrend,
  getSystemInfo,
  getTopProducts,
  getUploadedTables,
  logoutUser,
  type QueryResponse,
  restoreDemoDataset,
  uploadCsvFile,
  type UploadCsvResponse,
  type UploadedDataset,
} from "@/lib/api";

type Page =
  | "Overview"
  | "AI Analyst"
  | "Data Explorer"
  | "Business Insights"
  | "System Information";

type Message = {
  role: "user" | "assistant";
  content?: string | undefined;
  data?: QueryResponse | undefined;
  error?: string | undefined;
  streamingPhase?: string | undefined;
};

const navigation: {
  name: Page;
  icon: typeof LayoutDashboard;
}[] = [
  { name: "Overview", icon: LayoutDashboard },
  { name: "AI Analyst", icon: Sparkles },
  { name: "Data Explorer", icon: Table2 },
  { name: "Business Insights", icon: BarChart3 },
  { name: "System Information", icon: Settings2 },
];

const questions = [
  "What are the top 5 products by revenue?",
  "How many refunds were issued?",
  "Explain the return policy.",
  "How many refunds were issued, and how are refunds processed?",
];

function formatValue(value: unknown, currency = false) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }

  const number = Number(value);

  if (!Number.isFinite(number)) {
    return String(value);
  }

  return new Intl.NumberFormat("en-IN", {
    ...(currency
      ? {
          style: "currency",
          currency: "INR",
          maximumFractionDigits: 0,
        }
      : {}),
    maximumFractionDigits: 2,
  }).format(number);
}

function getRows(data: any): any[] {
  if (Array.isArray(data)) return data;
  if (Array.isArray(data?.data)) return data.data;
  if (Array.isArray(data?.rows)) return data.rows;
  if (Array.isArray(data?.results)) return data.results;
  return [];
}

function getMetric(data: any, keys: string[]) {
  if (!data || typeof data !== "object") return null;

  for (const key of keys) {
    if (data[key] !== undefined && data[key] !== null) {
      return data[key];
    }
  }

  return null;
}

function getResult(response: QueryResponse) {
  return response.result || {};
}

function getTableData(result: any) {
  if (!result?.columns || !result?.rows) return null;

  return {
    columns: result.columns as string[],
    rows: result.rows as unknown[][],
  };
}

function toFiniteNumber(raw: unknown): number | null {
  if (raw === null || raw === undefined || raw === "" || typeof raw === "boolean") {
    return null;
  }
  const cleaned = typeof raw === "string" ? raw.replaceAll(",", "").trim() : raw;
  const num = Number(cleaned);
  return Number.isFinite(num) ? num : null;
}

function normalizeChartRows(data: any) {
  const rows = getRows(data);

  return rows
    .map((item: any) => {
      if (Array.isArray(item)) {
        const val = toFiniteNumber(item[1]);
        if (val === null) return null;
        return {
          label: String(item[0] ?? "Unknown"),
          value: val,
        };
      }
      if (!item || typeof item !== "object") return null;

      const preferredLabel =
        item.month ??
        item.date ??
        item.product_name ??
        item.name ??
        item.label ??
        item.category ??
        item.status;

      const label =
        preferredLabel !== undefined && preferredLabel !== null && String(preferredLabel).trim() !== ""
          ? String(preferredLabel)
          : String(
              Object.values(item).find((v) => typeof v === "string" && v.trim() !== "") ?? ""
            );

      const preferredValue =
        item.revenue ??
        item.total_revenue ??
        item.quantity ??
        item.orders ??
        item.order_count ??
        item.count ??
        item.value;

      let value = toFiniteNumber(preferredValue);
      if (value === null) {
        for (const [k, v] of Object.entries(item)) {
          if (k === "count" || k === "month_sort" || k === "sort_key") continue;
          const candidate = toFiniteNumber(v);
          if (candidate !== null) {
            value = candidate;
            break;
          }
        }
      }

      if (!label || value === null) return null;
      return { label, value };
    })
    .filter((row): row is { label: string; value: number } => row !== null);
}

function Panel({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string | undefined;
  children: React.ReactNode;
}) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <div className="panel-title">{title}</div>
          {subtitle && (
            <div className="panel-description">{subtitle}</div>
          )}
        </div>
      </div>
      {children}
    </section>
  );
}

function EmptyChart({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  return (
    <div className="empty-chart">
      <div className="empty-chart-icon">
        <TrendingUp size={20} />
      </div>
      <strong>{title}</strong>
      <span>{description}</span>
    </div>
  );
}

function ResultTable({
  columns,
  rows,
}: {
  columns: string[];
  rows: unknown[][];
}) {
  if (!rows.length) {
    return <p className="muted">No records returned.</p>;
  }

  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column}>{column.replaceAll("_", " ")}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index}>
              {row.map((value, cellIndex) => (
                <td key={cellIndex}>
                  {value === null || value === undefined
                    ? "—"
                    : String(value)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function AnswerView({ data }: { data: QueryResponse }) {
  const intent = data.intent || "UNKNOWN";
  const result = getResult(data);

  if (intent === "DOCUMENT") {
    return (
      <div className="assistant-content">
        <span className="intent-tag">DOCUMENT ANSWER</span>
        <div className="chat-content">
          {data.answer || "No answer returned."}
        </div>
      </div>
    );
  }

  if (intent === "AMBIGUOUS") {
    return (
      <div className="assistant-content">
        <span className="intent-tag">CLARIFICATION</span>
        <p>
          {data.message ||
            "Please ask about business data or company policies."}
        </p>
      </div>
    );
  }

  if (intent === "HYBRID") {
    const table = getTableData(result.data_result);

    return (
      <div className="assistant-content">
        <span className="intent-tag">HYBRID ANALYSIS</span>

        <p className="chat-content">
          {result.final_answer || "Combined analysis completed."}
        </p>

        {table && (
          <div className="page-section">
            <strong>Data results</strong>
            <div style={{ marginTop: 12 }}>
              <ResultTable
                columns={table.columns}
                rows={table.rows}
              />
            </div>
          </div>
        )}

        {result.data_result?.sql && (
          <details className="page-section">
            <summary>View generated SQL</summary>
            <pre className="code-block">
              {result.data_result.sql}
            </pre>
          </details>
        )}

        {result.document_answer && (
          <details className="page-section">
            <summary>View document answer</summary>
            <p className="chat-content">
              {result.document_answer}
            </p>
          </details>
        )}
      </div>
    );
  }

  const table = getTableData(result);
  const insights = Array.isArray(result.insights)
    ? result.insights
    : result.insights
      ? [result.insights]
      : [];

  return (
    <div className="assistant-content">
      <span className="intent-tag">DATA ANALYSIS</span>

      {result.error ? (
        <div className="error-state">{result.error}</div>
      ) : (
        <p className="chat-content">
          {result.answer || "Your query was executed successfully."}
        </p>
      )}

      {table && (
        <div className="page-section">
          <strong>Query results</strong>
          <div style={{ marginTop: 12 }}>
            <ResultTable
              columns={table.columns}
              rows={table.rows}
            />
          </div>
        </div>
      )}

      {insights.length > 0 && (
        <div className="page-section">
          <strong>Business insights</strong>
          {insights.map((insight: string, index: number) => (
            <p key={index} className="chat-content">
              • {insight}
            </p>
          ))}
        </div>
      )}

      {result.sql && (
        <details className="page-section">
          <summary>View generated SQL</summary>
          <pre className="code-block">{result.sql}</pre>
        </details>
      )}
    </div>
  );
}

export default function Home() {
  const router = useRouter();
  const [authChecking, setAuthChecking] = useState(true);
  const [currentUser, setCurrentUser] = useState<AuthUser | null>(null);
  const [loggingOut, setLoggingOut] = useState(false);

  const [page, setPage] = useState<Page>("Overview");
  const [online, setOnline] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [lastUpdated, setLastUpdated] = useState("");

  const [summary, setSummary] = useState<any>(null);
  const [revenue, setRevenue] = useState<any>(null);
  const [products, setProducts] = useState<any>(null);
  const [orders, setOrders] = useState<any>(null);
  const [refunds, setRefunds] = useState<any>(null);
  const [systemInfo, setSystemInfo] = useState<any>(null);

  const [datasets, setDatasets] = useState<DashboardDataset[]>([]);
  const [demoStatus, setDemoStatus] = useState<DemoStatus | null>(null);
  const [activeDataset, setActiveDataset] = useState<string | null>(null);
  const [datasetOverview, setDatasetOverview] =
    useState<DatasetOverviewResponse | null>(null);
  const [datasetInsights, setDatasetInsights] = useState<string>("");
  const [insightsLoading, setInsightsLoading] = useState<boolean>(false);
  const [demoActionBusy, setDemoActionBusy] = useState<boolean>(false);
  const [datasetNotice, setDatasetNotice] = useState<string>("");
  const [datasetActionError, setDatasetActionError] = useState<string>("");
  const [confirmDeleteDemoOpen, setConfirmDeleteDemoOpen] = useState<boolean>(false);
  const [confirmDeleteUploaded, setConfirmDeleteUploaded] = useState<{
    id: string;
    name: string;
  } | null>(null);
  const [deletingUploadedId, setDeletingUploadedId] = useState<string | null>(null);

  const [dashboardError, setDashboardError] = useState("");
  const [sectionErrors, setSectionErrors] = useState<Record<string, string>>({});
  const [authConnectionError, setAuthConnectionError] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [question, setQuestion] = useState("");
  const [explorerQuestion, setExplorerQuestion] = useState("");
  const [explorerResult, setExplorerResult] =
    useState<QueryResponse | null>(null);
  const [chatError, setChatError] = useState("");

  const [selectedCsvFile, setSelectedCsvFile] = useState<File | null>(null);
  const [customTableName, setCustomTableName] = useState("");
  const [uploadingCsv, setUploadingCsv] = useState(false);
  const [uploadStatus, setUploadStatus] = useState("");
  const [dragActive, setDragActive] = useState(false);
  const [uploadResult, setUploadResult] = useState<UploadCsvResponse | null>(
    null
  );
  const [uploadError, setUploadError] = useState("");
  const [uploadedDatasets, setUploadedDatasets] = useState<UploadedDataset[]>(
    []
  );
  const csvInputRef = useRef<HTMLInputElement | null>(null);
  const dashboardReqRef = useRef(0);
  const streamAbortRef = useRef<AbortController | null>(null);
  const demoAutoSelectedRef = useRef(false);

  const today = new Intl.DateTimeFormat("en-US", {
    weekday: "long",
    month: "long",
    day: "numeric",
  }).format(new Date());

  const MAX_CSV_BYTES = 10 * 1024 * 1024;

  function selectCsvFile(file: File | null) {
    setUploadError("");
    if (!file) {
      setSelectedCsvFile(null);
      return;
    }
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setSelectedCsvFile(null);
      setUploadError("Only .csv files are supported.");
      return;
    }
    if (file.size === 0) {
      setSelectedCsvFile(null);
      setUploadError("Selected CSV file is empty.");
      return;
    }
    if (file.size > MAX_CSV_BYTES) {
      setSelectedCsvFile(null);
      setUploadError("CSV file exceeds maximum allowed size of 10 MB.");
      return;
    }
    setSelectedCsvFile(file);
  }

  const loadInsights = useCallback(async (datasetId: string, reqId: number) => {
    setInsightsLoading(true);
    setDatasetInsights("");
    try {
      const res = await getDatasetInsights(datasetId);
      if (dashboardReqRef.current === reqId) {
        setDatasetInsights(res.insights || "");
      }
    } catch {
      if (dashboardReqRef.current === reqId) {
        setDatasetInsights("");
      }
    } finally {
      if (dashboardReqRef.current === reqId) {
        setInsightsLoading(false);
      }
    }
  }, []);

  const loadDashboard = useCallback(
    async (datasetOverride?: string | null) => {
      const targetDataset =
        datasetOverride === undefined ? activeDataset : datasetOverride;
      const reqId = ++dashboardReqRef.current;

      setRefreshing(true);
      setDashboardError("");
      setSectionErrors({});

      const [healthResult, datasetsSettled] = await Promise.allSettled([
        checkHealth(),
        getDashboardDatasets(),
      ]);
      if (dashboardReqRef.current !== reqId) return;

      const healthOk =
        healthResult.status === "fulfilled" && Boolean(healthResult.value);

      if (datasetsSettled.status === "rejected" && datasetsSettled.reason instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }

      const datasetsResult =
        datasetsSettled.status === "fulfilled" ? datasetsSettled.value : null;

      if (datasetsResult?.datasets) {
        setDatasets(datasetsResult.datasets);
        setDemoStatus(datasetsResult.demo_status ?? null);
        setUploadedDatasets(
          datasetsResult.datasets
            .filter((d) => d.type === "uploaded" && d.table_name)
            .map((d) => ({
              table_name: d.table_name as string,
              schema: d.schema,
              row_count: d.row_count,
              columns: d.columns,
            }))
        );

        const hasDemoDataset = datasetsResult.datasets.some((d) => d.id === "ecommerce");
        const demoModeUser = Boolean(
          datasetsResult.demo_status?.is_demo_user ||
            currentUser?.is_demo ||
            currentUser?.role === "demo"
        );

        if (demoModeUser && !demoAutoSelectedRef.current && !targetDataset && hasDemoDataset) {
          demoAutoSelectedRef.current = true;
          setActiveDataset("ecommerce");
          return;
        }

        if (targetDataset === "ecommerce" && !hasDemoDataset) {
          setActiveDataset(null);
          setSummary(null);
          setRevenue(null);
          setProducts(null);
          setOrders(null);
          setRefunds(null);
          setDatasetOverview(null);
          setDatasetInsights("");
          setOnline(healthOk || datasetsSettled.status === "fulfilled");
          setLastUpdated(new Date().toLocaleTimeString());
          setRefreshing(false);
          return;
        }
      }

      if (!targetDataset) {
        setOnline(healthOk || datasetsSettled.status === "fulfilled");
        if (!healthOk && datasetsSettled.status === "rejected") {
          setDashboardError(
            datasetsSettled.reason instanceof Error
              ? datasetsSettled.reason.message
              : "Backend service is temporarily unavailable."
          );
        }
        setSummary(null);
        setRevenue(null);
        setProducts(null);
        setOrders(null);
        setRefunds(null);
        setDatasetOverview(null);
        setDatasetInsights("");
        setLastUpdated(new Date().toLocaleTimeString());
        setRefreshing(false);
        return;
      }

      if (targetDataset !== "ecommerce") {
        let overviewOk = false;
        try {
          const overviewRes = await getDatasetOverview(targetDataset);
          if (dashboardReqRef.current !== reqId) return;
          overviewOk = true;
          setDatasetOverview(overviewRes);
          setSectionErrors(overviewRes.section_errors || {});
        } catch (err) {
          if (dashboardReqRef.current !== reqId) return;
          if (err instanceof AuthRequiredError) {
            router.replace("/login");
            return;
          }
          setDatasetOverview(null);
          const detail =
            err instanceof Error
              ? err.message
              : `Unable to load overview for dataset '${targetDataset}'.`;
          setDashboardError(detail);
        } finally {
          if (dashboardReqRef.current === reqId) {
            setOnline(healthOk || overviewOk || datasetsSettled.status === "fulfilled");
            setSummary(null);
            setRevenue(null);
            setProducts(null);
            setOrders(null);
            setRefunds(null);
            setLastUpdated(new Date().toLocaleTimeString());
            setRefreshing(false);
          }
        }
        if (overviewOk) {
          loadInsights(targetDataset, reqId);
        } else {
          setDatasetInsights("");
        }
        return;
      }

      const results = await Promise.allSettled([
        getDashboardSummary("ecommerce"),
        getRevenueTrend("ecommerce"),
        getTopProducts("ecommerce"),
        getOrderAnalytics("ecommerce"),
        getRefundAnalytics("ecommerce"),
      ]);

      if (dashboardReqRef.current !== reqId) return;

      for (const res of results) {
        if (res.status === "rejected" && res.reason instanceof AuthRequiredError) {
          router.replace("/login");
          return;
        }
      }

      const [
        summaryResult,
        revenueResult,
        productsResult,
        ordersResult,
        refundsResult,
      ] = results;

      const nextErrors: Record<string, string> = {};
      const errMsg = (r: PromiseSettledResult<unknown>, label: string) =>
        r.status === "rejected"
          ? r.reason instanceof Error
            ? r.reason.message
            : `Unable to load ${label}.`
          : "";

      if (summaryResult.status === "rejected") nextErrors.summary = errMsg(summaryResult, "KPI summary");
      if (revenueResult.status === "rejected") nextErrors.revenue = errMsg(revenueResult, "revenue trend");
      if (productsResult.status === "rejected") nextErrors.products = errMsg(productsResult, "top products");
      if (ordersResult.status === "rejected") nextErrors.orders = errMsg(ordersResult, "order analytics");
      if (refundsResult.status === "rejected") nextErrors.refunds = errMsg(refundsResult, "refund analytics");

      setSummary(
        summaryResult.status === "fulfilled" ? summaryResult.value : null
      );
      setRevenue(
        revenueResult.status === "fulfilled" ? revenueResult.value : null
      );
      setProducts(
        productsResult.status === "fulfilled" ? productsResult.value : null
      );
      setOrders(
        ordersResult.status === "fulfilled" ? ordersResult.value : null
      );
      setRefunds(
        refundsResult.status === "fulfilled" ? refundsResult.value : null
      );
      setDatasetOverview(null);
      setSectionErrors(nextErrors);

      const anySucceeded = results.some((item) => item.status === "fulfilled");
      const allFailed = results.every((item) => item.status === "rejected");
      setOnline(healthOk || anySucceeded || datasetsSettled.status === "fulfilled");

      if (allFailed) {
        setDashboardError(
          nextErrors.summary || "Unable to load dashboard metrics from the backend service."
        );
      } else if (Object.keys(nextErrors).length > 0) {
        setDashboardError(
          "Some dashboard sections could not be loaded. Available metrics and charts are shown below."
        );
      }

      setLastUpdated(new Date().toLocaleTimeString());
      setRefreshing(false);
      loadInsights("ecommerce", reqId);
    },
    [activeDataset, currentUser?.is_demo, currentUser?.role, loadInsights, router]
  );

  useEffect(() => {
    let active = true;
    setAuthConnectionError("");
    getCurrentUser()
      .then((user) => {
        if (!active) return;
        if (!user) {
          router.replace("/login");
          return;
        }
        setCurrentUser(user);
        setAuthChecking(false);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof BackendUnavailableError) {
          setAuthConnectionError(err.message);
          setAuthChecking(false);
          return;
        }
        router.replace("/login");
      });
    return () => {
      active = false;
      streamAbortRef.current?.abort();
    };
  }, [router]);

  useEffect(() => {
    if (authChecking || !currentUser) return;
    loadDashboard(activeDataset);
  }, [activeDataset, authChecking, currentUser, loadDashboard]);

  async function handleLogout() {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await logoutUser();
    } catch {
      // Clear local state regardless and return to login screen
    } finally {
      setCurrentUser(null);
      setDatasets([]);
      setDemoStatus(null);
      setUploadedDatasets([]);
      setActiveDataset(null);
      demoAutoSelectedRef.current = false;
      setDatasetNotice("");
      setDatasetActionError("");
      setConfirmDeleteDemoOpen(false);
      setConfirmDeleteUploaded(null);
      setMessages([]);
      setExplorerResult(null);
      setDatasetOverview(null);
      setSummary(null);
      setRevenue(null);
      setProducts(null);
      setOrders(null);
      setRefunds(null);
      setDatasetInsights("");
      setLoggingOut(false);
      router.replace("/login");
    }
  }

  function handleSelectDataset(nextDataset: string | null) {
    const normalized = nextDataset === "" ? null : nextDataset;
    if (normalized === activeDataset) return;
    setActiveDataset(normalized);
    setExplorerResult(null);
    setChatError("");
  }

  async function handleDeleteDemoDataset() {
    if (demoActionBusy) return;
    setDemoActionBusy(true);
    setDatasetNotice("");
    setDatasetActionError("");
    try {
      const res = await deleteDemoDataset();
      setConfirmDeleteDemoOpen(false);
      if (res.demo_status) {
        setDemoStatus(res.demo_status);
      }
      const wasNull = activeDataset === null;
      setActiveDataset(null);
      setSummary(null);
      setRevenue(null);
      setProducts(null);
      setOrders(null);
      setRefunds(null);
      setDatasetOverview(null);
      setDatasetInsights("");
      setExplorerResult(null);
      setDatasetNotice(
        res.message ||
          "Demo: Original E-Commerce Database was removed from your workspace. You can restore it anytime."
      );
      if (wasNull) {
        await loadDashboard(null);
      }
    } catch (err) {
      setConfirmDeleteDemoOpen(false);
      if (err instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }
      setDatasetActionError(
        err instanceof Error ? err.message : "Unable to delete the demo dataset."
      );
    } finally {
      setDemoActionBusy(false);
    }
  }

  async function handleRestoreDemoDataset() {
    if (demoActionBusy) return;
    setDemoActionBusy(true);
    setDatasetNotice("");
    setDatasetActionError("");
    try {
      const res = await restoreDemoDataset();
      if (res.demo_status) {
        setDemoStatus(res.demo_status);
      }
      demoAutoSelectedRef.current = true;
      const alreadyEcommerce = activeDataset === "ecommerce";
      setActiveDataset("ecommerce");
      setDatasetNotice(
        res.message || "Demo: Original E-Commerce Database has been restored."
      );
      if (alreadyEcommerce) {
        await loadDashboard("ecommerce");
      }
    } catch (err) {
      if (err instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }
      setDatasetActionError(
        err instanceof Error ? err.message : "Unable to restore the demo dataset."
      );
    } finally {
      setDemoActionBusy(false);
    }
  }

  async function handleDeleteUploadedDataset(target: { id: string; name: string }) {
    if (deletingUploadedId) return;
    setDeletingUploadedId(target.id);
    setDatasetNotice("");
    setDatasetActionError("");
    try {
      const res = await deleteUploadedDataset(target.id);
      setConfirmDeleteUploaded(null);
      const wasActive =
        activeDataset === target.id ||
        activeDataset === res.table_name;
      if (wasActive) {
        setActiveDataset(null);
        setDatasetOverview(null);
        setDatasetInsights("");
        setExplorerResult(null);
      }
      setDatasetNotice(res.message || `Dataset '${target.name}' has been deleted.`);
      if (!wasActive || activeDataset === null) {
        await loadDashboard(wasActive ? null : activeDataset);
      }
    } catch (err) {
      setConfirmDeleteUploaded(null);
      if (err instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }
      setDatasetActionError(
        err instanceof Error ? err.message : "Unable to delete the dataset."
      );
    } finally {
      setDeletingUploadedId(null);
    }
  }

  useEffect(() => {
    if (page === "System Information" && online) {
      getSystemInfo()
        .then(setSystemInfo)
        .catch(() => setSystemInfo(null));
    }
  }, [page, online]);

  async function handleCsvUpload(event: React.FormEvent) {
    event.preventDefault();
    if (uploadingCsv) return;

    if (!selectedCsvFile) {
      setUploadError("Please choose a CSV file first.");
      return;
    }

    setUploadingCsv(true);
    setUploadStatus("Uploading and validating CSV...");
    setUploadError("");
    setUploadResult(null);

    try {
      const result = await uploadCsvFile(selectedCsvFile, customTableName);
      setUploadStatus("Preparing your dataset...");
      setUploadResult(result);
      setSelectedCsvFile(null);
      setCustomTableName("");
      if (csvInputRef.current) {
        csvInputRef.current.value = "";
      }

      const dsList = await getDashboardDatasets().catch(() => null);
      if (dsList?.datasets) {
        setDatasets(dsList.datasets);
        setUploadedDatasets(
          dsList.datasets
            .filter((d) => d.type === "uploaded" && d.table_name)
            .map((d) => ({
              table_name: d.table_name as string,
              schema: d.schema,
              row_count: d.row_count,
              columns: d.columns,
            }))
        );
      }

      setUploadStatus("Generating your dashboard...");
      setActiveDataset(result.dataset_id || result.table_name);
      setPage("Overview");
    } catch (error) {
      if (error instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }
      setUploadError(
        error instanceof Error ? error.message : "Failed to upload CSV file."
      );
    } finally {
      setUploadingCsv(false);
      setUploadStatus("");
    }
  }

  async function submitQuestion(
    value: string,
    mode: "chat" | "explorer"
  ) {
    const clean = value.trim();

    if (!clean || loading) return;

    setLoading(true);
    setChatError("");

    if (mode === "chat") {
      setMessages((current) => [
        ...current,
        { role: "user", content: clean },
        {
          role: "assistant",
          streamingPhase: "Understanding question...",
          data: {},
        },
      ]);
      setQuestion("");
    }

    try {
      if (mode === "chat") {
        streamAbortRef.current?.abort();
        const controller = new AbortController();
        streamAbortRef.current = controller;

        const updateLastAssistant = (updater: (prev: Message) => Message) => {
          setMessages((current) => {
            const next = [...current];
            const lastIdx = next.length - 1;
            const prevMsg = lastIdx >= 0 ? next[lastIdx] : undefined;
            if (prevMsg && prevMsg.role === "assistant") {
              next[lastIdx] = updater(prevMsg);
            }
            return next;
          });
        };

        await askAnalystStream(clean, activeDataset || undefined, {
          onPhase: (phase) => {
            updateLastAssistant((prev) => ({
              ...prev,
              streamingPhase: phase.message || "Analyzing...",
            }));
          },
          onMetadata: (partial) => {
            updateLastAssistant((prev) => ({
              ...prev,
              streamingPhase: "Streaming response...",
              data: partial,
            }));
          },
          onToken: (token) => {
            if (!token) return;
            updateLastAssistant((prev) => {
              const prevData: QueryResponse = prev.data ?? {};
              const intent = prevData.intent;
              if (intent === "DOCUMENT") {
                return {
                  ...prev,
                  data: {
                    ...prevData,
                    answer: `${prevData.answer || ""}${token}`,
                  },
                };
              }
              if (intent === "HYBRID") {
                return {
                  ...prev,
                  data: {
                    ...prevData,
                    result: {
                      ...(prevData.result ?? {}),
                      final_answer: `${prevData.result?.final_answer || ""}${token}`,
                    },
                  },
                };
              }
              if (intent === "DATA") {
                const prevInsights =
                  typeof prevData.result?.insights === "string"
                    ? prevData.result.insights
                    : "";
                return {
                  ...prev,
                  data: {
                    ...prevData,
                    result: {
                      ...(prevData.result ?? {}),
                      insights: `${prevInsights}${token}`,
                    },
                  },
                };
              }
              return prev;
            });
          },
          onDone: (finalResponse) => {
            updateLastAssistant(() => ({
              role: "assistant",
              data: finalResponse,
            }));
          },
        }, controller.signal);
      } else {
        const response = await askAnalyst(clean, activeDataset || undefined);
        setExplorerResult(response);
      }
    } catch (error) {
      if (error instanceof AuthRequiredError) {
        router.replace("/login");
        return;
      }
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
      const message =
        error instanceof Error
          ? error.message
          : "Unable to contact the API.";

      if (mode === "chat") {
        setMessages((current) => {
          const next = [...current];
          const lastIdx = next.length - 1;
          const prevMsg = lastIdx >= 0 ? next[lastIdx] : undefined;
          if (prevMsg && prevMsg.role === "assistant") {
            const hasPartialContent = Boolean(
              prevMsg.data?.intent &&
                (prevMsg.data?.answer ||
                  prevMsg.data?.result?.sql ||
                  prevMsg.data?.result?.rows ||
                  prevMsg.data?.result?.final_answer)
            );
            next[lastIdx] = hasPartialContent
              ? { role: "assistant", data: prevMsg.data, error: message }
              : { role: "assistant", error: message };
            return next;
          }
          return [...current, { role: "assistant", error: message }];
        });
      } else {
        setChatError(message);
      }
    } finally {
      setLoading(false);
    }
  }

  function goToAnalyst(prompt?: string) {
    setPage("AI Analyst");
    if (prompt) setQuestion(prompt);
  }

  const revenueRows = normalizeChartRows(revenue);
  const productRows = normalizeChartRows(products);
  const uploadedTrendRows = normalizeChartRows(datasetOverview?.trend?.rows);
  const uploadedPrimaryRows = normalizeChartRows(datasetOverview?.primary_chart?.rows);

  const revenueValue = getMetric(summary, [
    "total_revenue",
    "revenue",
  ]);

  const orderValue = getMetric(summary, [
    "total_orders",
    "orders",
  ]);

  const customerValue = getMetric(summary, [
    "total_customers",
    "customers",
  ]);

  const refundValue = getMetric(summary, [
    "total_refunds",
    "refunds",
  ]);

  const refundAmountValue = getMetric(summary, [
    "total_refund_amount",
  ]);

  const averageOrderValue = getMetric(summary, [
    "average_order_value",
  ]);

  const pageTitles: Record<Page, string> = {
    Overview: "Overview",
    "AI Analyst": "AI Analyst",
    "Data Explorer": "Data Explorer",
    "Business Insights": "Business Insights",
    "System Information": "System Information",
  };

  const kpiMetrics = [
    {
      label: "Total revenue",
      value: revenueValue,
      currency: true,
      foot: "All recorded orders",
      icon: BarChart3,
      green: true,
    },
    {
      label: "Total orders",
      value: orderValue,
      foot: "Orders recorded",
      icon: Table2,
    },
    {
      label: "Total customers",
      value: customerValue,
      foot: "Unique customers",
      icon: Activity,
    },
    {
      label: "Total refunds",
      value: refundValue,
      foot: "Refunds recorded",
      icon: ArrowDownRight,
    },
    {
      label: "Refund amount",
      value: refundAmountValue,
      currency: true,
      foot: "Total refund value",
      icon: ArrowDownRight,
    },
    {
      label: "Average order value",
      value: averageOrderValue,
      currency: true,
      foot: "Average revenue per order",
      icon: TrendingUp,
    },
  ];

  const activeDatasetInfo = datasets.find((d) => d.id === activeDataset);
  const userUploadedList = datasets.filter((d) => d.type === "uploaded");
  const demoDatasetInfo = datasets.find((d) => d.id === "ecommerce");
  const isDemoUser = Boolean(
    demoStatus?.is_demo_user || currentUser?.is_demo || currentUser?.role === "demo"
  );
  const canRestoreDemo = Boolean(
    isDemoUser && (demoStatus?.can_restore_demo || !demoDatasetInfo)
  );
  const activeDatasetLabel = !activeDataset
    ? "No dataset selected"
    : activeDataset === "ecommerce"
      ? "Demo: Original E-Commerce Database"
      : activeDatasetInfo?.name || datasetOverview?.display_name || activeDataset;
  const activeSuggestedQuestions =
    datasetOverview?.suggested_questions &&
    datasetOverview.suggested_questions.length > 0
      ? datasetOverview.suggested_questions
      : questions;
  const isUploadedActive = Boolean(activeDataset && activeDataset !== "ecommerce");
  const isDemoActive = activeDataset === "ecommerce";

  if (authChecking) {
    return (
      <div className="auth-loading-shell">
        Loading workspace...
      </div>
    );
  }

  if (authConnectionError && !currentUser) {
    return (
      <div className="auth-loading-shell" style={{ flexDirection: "column", gap: 14, padding: 24, textAlign: "center" }}>
        <div className="error-state" style={{ maxWidth: 460 }}>
          <strong>Unable to verify your workspace session</strong>
          <p style={{ margin: "6px 0 0" }}>{authConnectionError}</p>
        </div>
        <button
          type="button"
          className="button button-primary"
          onClick={() => window.location.reload()}
        >
          <RefreshCw size={15} />
          Retry connection
        </button>
      </div>
    );
  }

  if (!currentUser) {
    return (
      <div className="auth-loading-shell">
        Loading workspace...
      </div>
    );
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-row">
          <div className="brand-symbol">
            <Activity size={23} strokeWidth={2.5} />
          </div>
          <div className="brand-name">Datrix</div>
          <div className="brand-description">
            DATA ANALYTICS
          </div>
        </div>

        <div className="workspace-card" style={{ flexDirection: "column", alignItems: "stretch", gap: 8 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="workspace-icon">
              <Workflow size={21} />
            </div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="workspace-title">Active dataset</div>
              <div className="workspace-subtitle">
                {!activeDataset
                  ? isDemoUser
                    ? canRestoreDemo
                      ? "Upload CSV or restore demo"
                      : "Upload CSV or select demo"
                    : "Upload a CSV to begin"
                  : isUploadedActive
                    ? `Uploaded · ${activeDatasetInfo?.row_count ?? datasetOverview?.row_count ?? 0} rows`
                    : `Sample Demo · ${activeDatasetInfo?.table_count ?? 11} tables`}
              </div>
            </div>
          </div>

          <select
            aria-label="Active dataset"
            className="select-control"
            value={activeDataset || ""}
            onChange={(event) => {
              const val = event.target.value;
              handleSelectDataset(val || null);
              if (!val) setPage("Overview");
            }}
            style={{
              width: "100%",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: "7px 8px",
              fontSize: 12,
              fontWeight: 600,
              background: "white",
            }}
          >
            <option value="">Upload a new CSV dataset...</option>
            {userUploadedList.length > 0 && (
              <optgroup label="Your Uploaded Datasets">
                {userUploadedList.map((ds) => (
                  <option key={ds.id} value={ds.id}>
                    {ds.name} ({ds.row_count} rows)
                  </option>
                ))}
              </optgroup>
            )}
            {demoDatasetInfo && (
              <optgroup label="Sample / Demo Dataset">
                <option value="ecommerce">
                  Demo: Original E-Commerce ({demoDatasetInfo.row_count ?? 7095} rows)
                </option>
              </optgroup>
            )}
          </select>
          {canRestoreDemo && (
            <button
              type="button"
              className="button"
              disabled={demoActionBusy}
              onClick={handleRestoreDemoDataset}
              style={{
                width: "100%",
                justifyContent: "center",
                fontSize: 12,
                minHeight: 34,
                borderColor: "var(--forest)",
                color: "var(--forest)",
              }}
            >
              <RotateCcw size={14} />
              <span>{demoActionBusy ? "Restoring..." : "Restore Demo Dataset"}</span>
            </button>
          )}
        </div>

        <div className="nav-heading">WORKSPACE</div>

        <nav className="nav-list">
          {navigation.map((item) => {
            const Icon = item.icon;

            return (
              <button
                key={item.name}
                onClick={() => setPage(item.name)}
                className={`nav-item ${
                  page === item.name ? "active" : ""
                }`}
              >
                <Icon size={20} strokeWidth={1.8} />
                <span>{item.name}</span>
                {item.name === "AI Analyst" && (
                  <span className="nav-tag">AI</span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="sidebar-bottom">
          <div className="user-account-card">
            <div className="user-account-meta">
              <div className="user-account-name" style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                <span>{currentUser.name}</span>
                {isDemoUser && (
                  <span
                    className="intent-tag"
                    style={{
                      marginBottom: 0,
                      fontSize: 10,
                      padding: "2px 6px",
                      background: "#f3efe6",
                      color: "#6e5630",
                    }}
                  >
                    DEMO
                  </span>
                )}
              </div>
              <div className="user-account-email">{currentUser.email}</div>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              disabled={loggingOut}
              className="button"
              style={{ width: "100%", justifyContent: "center" }}
            >
              <LogOut size={15} />
              <span>{loggingOut ? "Signing out..." : "Sign out"}</span>
            </button>
          </div>
          <div className="sidebar-tech" style={{ marginTop: 12 }}>
            <strong style={{ color: "#57544d" }}>
              DATRIX PLATFORM
            </strong>
            <br />
            PostgreSQL · Llama 3.2
            <br />
            FastAPI · FAISS · RAG
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">
            <span>Workspace</span>
            <span>/</span>
            <strong>{pageTitles[page]}</strong>
          </div>

          <div className="topbar-actions">
            {isDemoActive && (
              <span
                className="intent-tag"
                style={{
                  marginBottom: 0,
                  background: "#f3efe6",
                  color: "#6e5630",
                }}
              >
                DEMO DATA
              </span>
            )}
            <span className="intent-tag" style={{ marginBottom: 0 }}>
              {activeDatasetLabel}
            </span>

            <span className="last-updated">
              Updated {lastUpdated || "Not updated"}
            </span>

            <button
              className="icon-button"
              onClick={() => loadDashboard(activeDataset)}
              title="Refresh dashboard"
              disabled={refreshing}
            >
              <RefreshCw
                size={18}
                className={refreshing ? "animate-spin" : ""}
              />
            </button>

            <div className="connection-pill">
              <span
                className={`connection-dot ${
                  online ? "online" : ""
                }`}
              />
              {online ? "Connected" : "Disconnected"}
            </div>
          </div>
        </header>

        <div className="content">
          {datasetNotice && (
            <div
              style={{
                marginBottom: 16,
                padding: "12px 14px",
                borderRadius: 8,
                border: "1px solid #cce3d2",
                background: "#f2f8f4",
                color: "#166534",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
                fontSize: 13,
              }}
            >
              <span>{datasetNotice}</span>
              <button
                type="button"
                className="text-action"
                onClick={() => setDatasetNotice("")}
              >
                Dismiss
              </button>
            </div>
          )}

          {datasetActionError && (
            <div
              className="error-state"
              style={{
                marginBottom: 16,
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: 12,
              }}
            >
              <span>{datasetActionError}</span>
              <button
                type="button"
                className="text-action"
                onClick={() => setDatasetActionError("")}
              >
                Dismiss
              </button>
            </div>
          )}

          {page === "Overview" && !activeDataset && (
            <>
              <div className="eyebrow">
                {today} &nbsp; — &nbsp; DATRIX
              </div>

              <div className="page-heading-row">
                <div>
                  <h1 className="page-title">
                    {isDemoUser
                      ? "Recruiter Interactive Demo Workspace"
                      : "Your Data. Your Questions. Your Intelligence."}
                    <span className="title-mark">↗</span>
                  </h1>
                  <p className="page-subtitle">
                    {isDemoUser
                      ? canRestoreDemo
                        ? "Upload your own CSV dataset below, or restore the shared Demo: Original E-Commerce Database anytime."
                        : "Explore the live Demo: Original E-Commerce Database or upload your own CSV dataset for KPIs, SQL generation, and insights."
                      : "Upload your dataset and let AI uncover trends, answer questions, and turn raw data into actionable insights."}
                  </p>
                </div>
              </div>

              <div className="page-section">
                <Panel
                  title="Start analysing your data"
                  subtitle="Upload a CSV file to generate your first AI-powered dashboard."
                >
                  {isDemoUser && (
                    <div
                      style={{
                        marginTop: 14,
                        padding: "10px 12px",
                        borderRadius: 8,
                        border: "1px solid #e6dcc8",
                        background: "#fbf8f1",
                        color: "#6e5630",
                        fontSize: 12.5,
                        lineHeight: 1.45,
                      }}
                    >
                      <strong>Shared Recruiter Demo:</strong> All visitors using{" "}
                      <em>Try Interactive Demo</em> share this workspace, so CSV datasets uploaded here
                      will be visible to other recruiters until deleted. Do not upload sensitive or
                      confidential data.
                    </div>
                  )}
                  <form
                    onSubmit={handleCsvUpload}
                    style={{
                      marginTop: 18,
                      display: "flex",
                      flexDirection: "column",
                      gap: 14,
                    }}
                  >
                    <input
                      ref={csvInputRef}
                      type="file"
                      accept=".csv,text/csv"
                      className="sr-only-input"
                      onChange={(event) => {
                        selectCsvFile(event.target.files?.[0] || null);
                      }}
                    />

                    <div
                      className={`upload-dropzone ${dragActive ? "dragging" : ""}`}
                      role="button"
                      tabIndex={0}
                      onClick={() => {
                        if (!uploadingCsv) csvInputRef.current?.click();
                      }}
                      onKeyDown={(event) => {
                        if (
                          !uploadingCsv &&
                          (event.key === "Enter" || event.key === " ")
                        ) {
                          event.preventDefault();
                          csvInputRef.current?.click();
                        }
                      }}
                      onDragOver={(event) => {
                        event.preventDefault();
                        setDragActive(true);
                      }}
                      onDragLeave={(event) => {
                        event.preventDefault();
                        setDragActive(false);
                      }}
                      onDrop={(event) => {
                        event.preventDefault();
                        setDragActive(false);
                        if (uploadingCsv) return;
                        const dropped = event.dataTransfer.files?.[0] || null;
                        selectCsvFile(dropped);
                      }}
                    >
                      <div className="upload-dropzone-icon">
                        <Upload size={22} />
                      </div>
                      <div style={{ fontWeight: 600, fontSize: 15 }}>
                        {selectedCsvFile
                          ? selectedCsvFile.name
                          : "Drag and drop your CSV file here"}
                      </div>
                      <div className="muted" style={{ fontSize: 12, marginTop: 6 }}>
                        {selectedCsvFile
                          ? `Ready to upload · ${(selectedCsvFile.size / 1024).toFixed(1)} KB`
                          : "Supported format: CSV · Max size 10 MB · Up to 100,000 rows & 100 columns"}
                      </div>
                      <div style={{ marginTop: 14 }}>
                        <button
                          type="button"
                          className="button"
                          disabled={uploadingCsv}
                          onClick={(event) => {
                            event.stopPropagation();
                            setUploadError("");
                            csvInputRef.current?.click();
                          }}
                        >
                          <Table2 size={16} />
                          Choose CSV
                        </button>
                      </div>
                    </div>

                    <input
                      className="query-box"
                      value={customTableName}
                      onChange={(event) =>
                        setCustomTableName(event.target.value)
                      }
                      placeholder="Optional dataset name (defaults to CSV file name)"
                    />

                    <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                      <button
                        className="button button-primary"
                        type="submit"
                        disabled={uploadingCsv}
                      >
                        {uploadingCsv ? (
                          <Loader2 size={16} className="animate-spin" />
                        ) : (
                          <Upload size={16} />
                        )}
                        {uploadingCsv ? "Uploading..." : "Upload CSV"}
                      </button>

                      {uploadStatus && (
                        <span className="muted" style={{ fontSize: 13 }}>
                          {uploadStatus}
                        </span>
                      )}
                    </div>
                  </form>

                  {uploadError && (
                    <div className="error-state" style={{ marginTop: 14 }}>
                      {uploadError}
                    </div>
                  )}

                  {uploadResult && (
                    <div
                      style={{
                        marginTop: 16,
                        padding: 14,
                        borderRadius: 8,
                        border: "1px solid #cce3d2",
                        background: "#f2f8f4",
                      }}
                    >
                      <div style={{ fontWeight: 600, color: "#166534" }}>
                        Uploaded {uploadResult.table_name} ({uploadResult.rows_imported} rows)
                      </div>
                    </div>
                  )}
                </Panel>
              </div>

              {userUploadedList.length > 0 && (
                <div className="page-section">
                  <Panel
                    title="Your uploaded datasets"
                    subtitle="Select a previously uploaded CSV dataset to open its dashboard or delete it."
                  >
                    <div
                      style={{
                        display: "flex",
                        flexWrap: "wrap",
                        gap: 10,
                        marginTop: 16,
                      }}
                    >
                      {userUploadedList.map((ds) => (
                        <div
                          key={ds.id}
                          style={{ display: "inline-flex", alignItems: "center", gap: 6 }}
                        >
                          <button
                            type="button"
                            className="button"
                            onClick={() => handleSelectDataset(ds.id)}
                          >
                            <Database size={15} />
                            {ds.name} ({ds.row_count} rows)
                          </button>
                          <button
                            type="button"
                            className="button"
                            title={`Delete ${ds.name}`}
                            aria-label={`Delete ${ds.name}`}
                            disabled={deletingUploadedId === ds.id}
                            onClick={() =>
                              setConfirmDeleteUploaded({ id: ds.id, name: ds.name })
                            }
                            style={{ padding: "8px 10px", color: "var(--danger)" }}
                          >
                            <Trash2 size={14} />
                          </button>
                        </div>
                      ))}
                    </div>
                  </Panel>
                </div>
              )}

              <div className="page-section">
                <Panel
                  title={
                    isDemoUser
                      ? canRestoreDemo
                        ? "Demo Dataset Removed"
                        : "Demo: Original E-Commerce Dataset"
                      : "Sample / Demo Dataset (Optional)"
                  }
                  subtitle={
                    isDemoUser
                      ? canRestoreDemo
                        ? "The demo dataset is currently unlinked from this demo workspace. Restore it without affecting shared data."
                        : "Explore or safely remove the built-in e-commerce dataset from your interactive demo workspace."
                      : "Preview the platform using the built-in sample e-commerce database without uploading a file."
                  }
                >
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "space-between",
                      flexWrap: "wrap",
                      gap: 12,
                      marginTop: 14,
                    }}
                  >
                    {demoDatasetInfo ? (
                      <>
                        <span className="muted" style={{ fontSize: 13 }}>
                          Demo: Original E-Commerce · {demoDatasetInfo.table_count ?? 11} tables ·{" "}
                          {demoDatasetInfo.row_count ?? 7095} rows (clearly marked as demo data)
                        </span>
                        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                          <button
                            type="button"
                            className="button button-primary"
                            onClick={() => handleSelectDataset("ecommerce")}
                          >
                            <Sparkles size={15} />
                            Explore Demo Dataset
                          </button>
                          {isDemoUser && (
                            <button
                              type="button"
                              className="button"
                              disabled={demoActionBusy}
                              onClick={() => setConfirmDeleteDemoOpen(true)}
                              style={{ color: "var(--danger)", borderColor: "#e2c2c2" }}
                            >
                              <Trash2 size={15} />
                              Delete Demo Dataset
                            </button>
                          )}
                        </div>
                      </>
                    ) : (
                      <>
                        <span className="muted" style={{ fontSize: 13 }}>
                          Demo: Original E-Commerce Database is currently removed from this demo workspace.
                        </span>
                        {isDemoUser && (
                          <button
                            type="button"
                            className="button button-primary"
                            disabled={demoActionBusy}
                            onClick={handleRestoreDemoDataset}
                          >
                            <RotateCcw size={15} />
                            {demoActionBusy ? "Restoring..." : "Restore Demo Dataset"}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </Panel>
              </div>
            </>
          )}

          {page === "Overview" && activeDataset && (
            <>
              <div className="eyebrow">
                {today} &nbsp; — &nbsp; EXECUTIVE OVERVIEW
              </div>

              <div className="page-heading-row">
                <div>
                  <h1 className="page-title">
                    {isUploadedActive
                      ? activeDatasetLabel
                      : "Sample E-Commerce Overview"}
                    <span className="title-mark">↗</span>
                  </h1>
                  <p className="page-subtitle">
                    {isUploadedActive
                      ? `Uploaded dataset (${activeDataset}) · ${
                          datasetOverview?.row_count ?? 0
                        } rows · ${datasetOverview?.column_count ?? 0} columns`
                      : "Sample / Demo dataset (11 e-commerce tables). Upload your own CSV anytime."}
                  </p>
                </div>

                <div className="heading-actions">
                  <button
                    className="button"
                    onClick={() => handleSelectDataset(null)}
                  >
                    <Upload size={17} />
                    Upload new CSV
                  </button>
                  {isDemoUser && isDemoActive && (
                    <button
                      type="button"
                      className="button"
                      disabled={demoActionBusy}
                      onClick={() => setConfirmDeleteDemoOpen(true)}
                      style={{ color: "var(--danger)", borderColor: "#e2c2c2" }}
                    >
                      <Trash2 size={16} />
                      Delete Demo Dataset
                    </button>
                  )}
                  {isUploadedActive && activeDatasetInfo && (
                    <button
                      type="button"
                      className="button"
                      onClick={() =>
                        setConfirmDeleteUploaded({
                          id: activeDatasetInfo.id,
                          name: activeDatasetLabel,
                        })
                      }
                      style={{ color: "var(--danger)", borderColor: "#e2c2c2" }}
                    >
                      <Trash2 size={16} />
                      Delete Dataset
                    </button>
                  )}
                  <button
                    className="button"
                    onClick={() => setPage("Data Explorer")}
                  >
                    <Database size={17} />
                    Explore data
                  </button>
                  <button
                    className="button button-primary"
                    onClick={() => setPage("AI Analyst")}
                  >
                    <Sparkles size={17} />
                    Ask Analyst
                  </button>
                </div>
              </div>

              <div className="performance-row">
                <div className="performance-title">
                  Performance overview
                  <span className="status-inline">
                    <span
                      className={`connection-dot ${
                        online ? "online" : ""
                      }`}
                    />
                    {online ? "API connected" : "API unavailable"}
                  </span>
                </div>

                <div className="performance-actions">
                  <span className="muted" style={{ fontSize: 12 }}>
                    {isUploadedActive ? activeDataset : "All recorded data"}
                  </span>
                  <button
                    className="text-action"
                    onClick={() => loadDashboard(activeDataset)}
                  >
                    <RefreshCw size={15} />
                    Refresh
                  </button>
                </div>
              </div>

              {dashboardError && (
                <div className="warning-banner">
                  <WifiOff size={20} />
                  <div className="warning-copy">
                    <strong>Dashboard data is unavailable</strong>
                    <p>{dashboardError}</p>
                  </div>
                  <button onClick={() => loadDashboard(activeDataset)}>
                    Try again
                  </button>
                </div>
              )}

              {isUploadedActive ? (
                refreshing && !datasetOverview ? (
                  <div className="page-section">
                    <Panel
                      title="Generating your dashboard..."
                      subtitle={`Preparing metrics, charts, and breakdowns for ${activeDataset}.`}
                    >
                      <div className="loading" style={{ paddingTop: 12 }}>
                        <Loader2 size={16} className="animate-spin" />
                        &nbsp; Generating your dashboard...
                      </div>
                    </Panel>
                  </div>
                ) : datasetOverview?.is_empty ? (
                  <div className="page-section">
                    <Panel
                      title="Empty dataset"
                      subtitle={`Table ${activeDataset} has 0 rows.`}
                    >
                      <p className="muted">
                        Upload a CSV with data rows or switch to another dataset in the sidebar.
                      </p>
                    </Panel>
                  </div>
                ) : (
                  <>
                    <div className="kpi-grid">
                      {(datasetOverview?.kpis || []).map((metric) => (
                        <div className="kpi-card" key={metric.label}>
                          <div className="kpi-top">
                            <span className="kpi-label">
                              {metric.label}
                            </span>
                            <span
                              className={`kpi-icon ${
                                metric.highlight ? "green" : ""
                              }`}
                            >
                              <BarChart3 size={19} />
                            </span>
                          </div>

                          <div className="kpi-value">
                            {formatValue(metric.value)}
                          </div>

                          <div className="kpi-foot">
                            <span>{metric.footnote || activeDataset}</span>
                            <span>—</span>
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="analytics-grid">
                      <Panel
                        title={
                          datasetOverview?.trend?.title || "Trend overview"
                        }
                        subtitle={datasetOverview?.trend?.subtitle}
                      >
                        {sectionErrors.trend ? (
                          <div className="error-state" style={{ marginTop: 14 }}>
                            {sectionErrors.trend}
                          </div>
                        ) : uploadedTrendRows.length ? (
                          <div className="chart-wrap">
                            <ResponsiveContainer width="100%" height={275} minWidth={0}>
                              <AreaChart data={uploadedTrendRows}>
                                <defs>
                                  <linearGradient
                                    id="uploadedTrendFill"
                                    x1="0"
                                    y1="0"
                                    x2="0"
                                    y2="1"
                                  >
                                    <stop
                                      offset="0%"
                                      stopColor="#166534"
                                      stopOpacity={0.16}
                                    />
                                    <stop
                                      offset="95%"
                                      stopColor="#166534"
                                      stopOpacity={0}
                                    />
                                  </linearGradient>
                                </defs>
                                <CartesianGrid
                                  stroke="#eeece6"
                                  vertical={false}
                                />
                                <XAxis
                                  dataKey="label"
                                  tick={{ fill: "#89867e", fontSize: 11 }}
                                  axisLine={false}
                                  tickLine={false}
                                />
                                <YAxis
                                  tick={{ fill: "#89867e", fontSize: 11 }}
                                  axisLine={false}
                                  tickLine={false}
                                  tickFormatter={(v) => formatValue(v)}
                                />
                                <Tooltip
                                  formatter={(v) => formatValue(v)}
                                  contentStyle={{
                                    border: "1px solid #e5e3dc",
                                    borderRadius: 7,
                                    fontSize: 12,
                                  }}
                                />
                                <Area
                                  type="monotone"
                                  dataKey="value"
                                  stroke="#166534"
                                  strokeWidth={2.2}
                                  fill="url(#uploadedTrendFill)"
                                />
                              </AreaChart>
                            </ResponsiveContainer>
                          </div>
                        ) : (
                          <EmptyChart
                            title="No time-series or secondary chart"
                            description="This dataset has no date or secondary grouping column."
                          />
                        )}
                      </Panel>

                      <Panel
                        title={
                          datasetOverview?.primary_chart?.title ||
                          "Category breakdown"
                        }
                        subtitle={datasetOverview?.primary_chart?.subtitle}
                      >
                        {sectionErrors.primary_chart ? (
                          <div className="error-state" style={{ marginTop: 14 }}>
                            {sectionErrors.primary_chart}
                          </div>
                        ) : uploadedPrimaryRows.length ? (
                          <div className="chart-wrap">
                            <ResponsiveContainer width="100%" height={275} minWidth={0}>
                              <BarChart
                                data={uploadedPrimaryRows}
                                layout="vertical"
                                margin={{
                                  left: 5,
                                  right: 12,
                                  top: 5,
                                  bottom: 5,
                                }}
                              >
                                <CartesianGrid
                                  stroke="#eeece6"
                                  horizontal={false}
                                />
                                <XAxis
                                  type="number"
                                  tick={{ fill: "#89867e", fontSize: 10 }}
                                  axisLine={false}
                                  tickLine={false}
                                  tickFormatter={(v) => formatValue(v)}
                                />
                                <YAxis
                                  type="category"
                                  dataKey="label"
                                  width={115}
                                  tick={{ fill: "#68655e", fontSize: 10 }}
                                  tickFormatter={(v) => {
                                    const s = String(v ?? "");
                                    return s.length > 18 ? `${s.slice(0, 17)}…` : s;
                                  }}
                                  axisLine={false}
                                  tickLine={false}
                                />
                                <Tooltip
                                  formatter={(v) => formatValue(v)}
                                  contentStyle={{
                                    border: "1px solid #e5e3dc",
                                    borderRadius: 7,
                                    fontSize: 12,
                                  }}
                                />
                                <Bar
                                  dataKey="value"
                                  fill="#166534"
                                  radius={[0, 3, 3, 0]}
                                  barSize={19}
                                />
                              </BarChart>
                            </ResponsiveContainer>
                          </div>
                        ) : (
                          <EmptyChart
                            title="No chartable breakdown"
                            description="Upload a dataset with numeric or categorical columns to chart."
                          />
                        )}
                      </Panel>
                    </div>

                    <div className="page-section">
                      <Panel
                        title="AI-generated dataset insights"
                        subtitle={`Automated insights for ${activeDatasetLabel}`}
                      >
                        {insightsLoading ? (
                          <p className="loading">Generating insights...</p>
                        ) : datasetInsights ? (
                          <p className="chat-content" style={{ marginTop: 12 }}>
                            {datasetInsights}
                          </p>
                        ) : (
                          <p className="muted" style={{ marginTop: 12 }}>
                            No automated insights available for this dataset.
                          </p>
                        )}
                      </Panel>
                    </div>

                    <div className="lower-grid">
                      <Panel
                        title={
                          datasetOverview?.primary_breakdown?.title ||
                          "Primary breakdown"
                        }
                        subtitle={datasetOverview?.primary_breakdown?.subtitle}
                      >
                        {datasetOverview?.primary_breakdown?.rows?.length ? (
                          <ResultTable
                            columns={datasetOverview.primary_breakdown.columns}
                            rows={datasetOverview.primary_breakdown.rows}
                          />
                        ) : (
                          <EmptyChart
                            title="No category breakdown"
                            description="No low-cardinality grouping column found."
                          />
                        )}
                      </Panel>

                      <Panel
                        title={
                          datasetOverview?.secondary_breakdown?.title ||
                          "Secondary breakdown"
                        }
                        subtitle={
                          datasetOverview?.secondary_breakdown?.subtitle
                        }
                      >
                        {datasetOverview?.secondary_breakdown?.rows?.length ? (
                          <ResultTable
                            columns={
                              datasetOverview.secondary_breakdown.columns
                            }
                            rows={datasetOverview.secondary_breakdown.rows}
                          />
                        ) : (
                          <EmptyChart
                            title="No secondary breakdown"
                            description="No second categorical column found."
                          />
                        )}
                      </Panel>
                    </div>

                    <div className="page-section">
                      <Panel
                        title={
                          datasetOverview?.sample_records?.title ||
                          "Dataset records"
                        }
                        subtitle={`Showing up to 10 rows from ${activeDataset}`}
                      >
                        {datasetOverview?.sample_records?.rows?.length ? (
                          <ResultTable
                            columns={datasetOverview.sample_records.columns}
                            rows={datasetOverview.sample_records.rows}
                          />
                        ) : (
                          <p className="muted">No records available.</p>
                        )}
                      </Panel>
                    </div>
                  </>
                )
              ) : (
                <>

              <div className="kpi-grid">
                {kpiMetrics.map((metric) => {
                  const Icon = metric.icon;

                  return (
                    <div className="kpi-card" key={metric.label}>
                      <div className="kpi-top">
                        <span className="kpi-label">
                          {metric.label}
                        </span>
                        <span
                          className={`kpi-icon ${
                            metric.green ? "green" : ""
                          }`}
                        >
                          <Icon size={19} />
                        </span>
                      </div>

                      <div className="kpi-value">
                        {metric.currency
                          ? formatValue(metric.value, true)
                          : formatValue(metric.value)}
                      </div>

                      <div className="kpi-foot">
                        <span>{metric.foot}</span>
                        <span>—</span>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="analytics-grid">
                <Panel
                  title="Revenue over time"
                  subtitle="Monthly revenue performance"
                >
                  {sectionErrors.revenue ? (
                    <div className="error-state" style={{ marginTop: 14 }}>
                      {sectionErrors.revenue}
                    </div>
                  ) : revenueRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height={275}
                        minWidth={0}
                      >
                        <AreaChart data={revenueRows}>
                          <defs>
                            <linearGradient
                              id="revenueFill"
                              x1="0"
                              y1="0"
                              x2="0"
                              y2="1"
                            >
                              <stop
                                offset="0%"
                                stopColor="#166534"
                                stopOpacity={0.16}
                              />
                              <stop
                                offset="95%"
                                stopColor="#166534"
                                stopOpacity={0}
                              />
                            </linearGradient>
                          </defs>

                          <CartesianGrid
                            stroke="#eeece6"
                            vertical={false}
                          />
                          <XAxis
                            dataKey="label"
                            tick={{
                              fill: "#89867e",
                              fontSize: 11,
                            }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <YAxis
                            tick={{
                              fill: "#89867e",
                              fontSize: 11,
                            }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                            contentStyle={{
                              border: "1px solid #e5e3dc",
                              borderRadius: 7,
                              fontSize: 12,
                            }}
                          />
                          <Area
                            type="monotone"
                            dataKey="value"
                            stroke="#166534"
                            strokeWidth={2.2}
                            fill="url(#revenueFill)"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No revenue data yet"
                      description="Connect the dashboard API to see your monthly trend."
                    />
                  )}
                </Panel>

                <Panel
                  title="Revenue by product"
                  subtitle="Top products by total revenue"
                >
                  {sectionErrors.products ? (
                    <div className="error-state" style={{ marginTop: 14 }}>
                      {sectionErrors.products}
                    </div>
                  ) : productRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height={275}
                        minWidth={0}
                      >
                        <BarChart
                          data={productRows}
                          layout="vertical"
                          margin={{
                            left: 5,
                            right: 12,
                            top: 5,
                            bottom: 5,
                          }}
                        >
                          <CartesianGrid
                            stroke="#eeece6"
                            horizontal={false}
                          />
                          <XAxis
                            type="number"
                            tick={{
                              fill: "#89867e",
                              fontSize: 10,
                            }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <YAxis
                            type="category"
                            dataKey="label"
                            width={115}
                            tick={{
                              fill: "#68655e",
                              fontSize: 10,
                            }}
                            tickFormatter={(v) => {
                              const s = String(v ?? "");
                              return s.length > 18 ? `${s.slice(0, 17)}…` : s;
                            }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                            contentStyle={{
                              border: "1px solid #e5e3dc",
                              borderRadius: 7,
                              fontSize: 12,
                            }}
                          />
                          <Bar
                            dataKey="value"
                            fill="#166534"
                            radius={[0, 3, 3, 0]}
                            barSize={19}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No product data yet"
                      description="Top products will appear when the API provides them."
                    />
                  )}
                </Panel>
              </div>

              <div className="lower-grid">
                <Panel
                  title="Order performance"
                  subtitle="Order activity from available business data"
                >
                  {sectionErrors.orders ? (
                    <div className="error-state" style={{ marginTop: 14 }}>
                      {sectionErrors.orders}
                    </div>
                  ) : getRows(orders).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(orders)[0])}
                      rows={getRows(orders).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No order analytics yet"
                      description="Order analytics will appear when the endpoint is connected."
                    />
                  )}
                </Panel>

                <Panel
                  title="Refund overview"
                  subtitle="Refund and return statistics"
                >
                  {sectionErrors.refunds ? (
                    <div className="error-state" style={{ marginTop: 14 }}>
                      {sectionErrors.refunds}
                    </div>
                  ) : getRows(refunds).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(refunds)[0])}
                      rows={getRows(refunds).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No refund breakdown yet"
                      description="Refund details will appear when the endpoint is connected."
                    />
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title="AI-generated business insights"
                  subtitle="Automated insights for the original e-commerce database"
                >
                  {insightsLoading ? (
                    <p className="loading">Generating insights...</p>
                  ) : datasetInsights ? (
                    <p className="chat-content" style={{ marginTop: 12 }}>
                      {datasetInsights}
                    </p>
                  ) : (
                    <p className="muted" style={{ marginTop: 12 }}>
                      Connect the backend to view AI insights.
                    </p>
                  )}
                </Panel>
              </div>
              </>
              )}

              <p className="footer-note">
                Datrix · AI-Powered Data Analytics Platform
              </p>
            </>
          )}

          {page === "AI Analyst" && (
            <>
              <div className="eyebrow">
                INTELLIGENCE / AI ANALYST
              </div>

              <div className="page-heading-row">
                <div>
                  <h1 className="page-title">AI Analyst</h1>
                  <p className="page-subtitle">
                    {!activeDataset
                      ? "Upload a CSV dataset to analyse your own data, or ask about company policy documents."
                      : isUploadedActive
                        ? `Querying uploaded dataset: ${activeDatasetLabel} (${activeDataset}) · Policy documents also available`
                        : "Querying Demo E-Commerce dataset and company documents."}
                  </p>
                </div>

                <button
                  className="button"
                  onClick={() => {
                    streamAbortRef.current?.abort();
                    setMessages([]);
                    setLoading(false);
                  }}
                >
                  New conversation
                </button>
              </div>

              {!activeDataset && (
                <div className="page-section">
                  <Panel
                    title={
                      isDemoUser && canRestoreDemo
                        ? "Demo dataset is currently removed"
                        : "Upload a dataset to get started"
                    }
                    subtitle={
                      isDemoUser && canRestoreDemo
                        ? "You can still ask company policy questions below, or restore the Demo: Original E-Commerce Database to ask data questions."
                        : "No dataset is currently selected. Upload your CSV to ask natural-language data questions, or explore the optional demo dataset."
                    }
                  >
                    <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 14 }}>
                      <button
                        type="button"
                        className="button button-primary"
                        onClick={() => setPage("Overview")}
                      >
                        <Upload size={16} />
                        Upload CSV dataset
                      </button>
                      {demoDatasetInfo ? (
                        <button
                          type="button"
                          className="button"
                          onClick={() => handleSelectDataset("ecommerce")}
                        >
                          <Sparkles size={16} />
                          Explore Demo Dataset
                        </button>
                      ) : isDemoUser ? (
                        <button
                          type="button"
                          className="button button-primary"
                          disabled={demoActionBusy}
                          onClick={handleRestoreDemoDataset}
                        >
                          <RotateCcw size={16} />
                          {demoActionBusy ? "Restoring..." : "Restore Demo Dataset"}
                        </button>
                      ) : null}
                    </div>
                  </Panel>
                </div>
              )}

              <div className="page-section">
                <div className="panel">
                  <div className="panel-title">
                    {activeDataset
                      ? `Suggested questions (${activeDatasetLabel})`
                      : "Policy document questions"}
                  </div>
                  <div className="panel-description">
                    {isUploadedActive
                      ? "Generated dynamically from the active dataset schema."
                      : !activeDataset
                        ? "Ask about company policies now, or upload a CSV dataset first."
                        : "Start with a sample demo question or ask about a policy."}
                  </div>

                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 9,
                      marginTop: 15,
                    }}
                  >
                    {(activeDataset
                      ? activeSuggestedQuestions
                      : [
                          "Explain the return policy.",
                          "What is the shipping policy?",
                          "How are payment refunds processed?",
                        ]
                    ).map((item) => (
                      <button
                        key={item}
                        className="button"
                        style={{
                          fontSize: 12,
                          minHeight: 37,
                        }}
                        onClick={() =>
                          submitQuestion(item, "chat")
                        }
                        disabled={loading}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <div className="chat-list">
                {messages.map((message, index) => (
                  <div className="chat-message" key={index}>
                    <div className="chat-role">
                      {message.role === "user"
                        ? "YOU"
                        : "DATRIX"}
                    </div>

                    {message.role === "user" ? (
                      <div className="user-bubble">
                        {message.content}
                      </div>
                    ) : (
                      <>
                        {message.streamingPhase ? (
                          <div className="stream-status-pill" style={{ marginBottom: 10 }}>
                            <Loader2 size={13} className="animate-spin" />
                            <span>{message.streamingPhase}</span>
                          </div>
                        ) : null}
                        {message.data && (message.data.intent || message.data.answer || message.data.result || message.data.message) ? (
                          <AnswerView data={message.data} />
                        ) : null}
                        {message.error ? (
                          <div className="error-state" style={message.data?.intent ? { marginTop: 10 } : undefined}>
                            {message.error}
                          </div>
                        ) : null}
                      </>
                    )}
                  </div>
                ))}
              </div>

              {loading && (
                <div className="loading">
                  <Loader2
                    size={16}
                    className="animate-spin"
                  />
                  &nbsp; Analysing your question...
                </div>
              )}

              <form
                className="page-section"
                onSubmit={(event) => {
                  event.preventDefault();
                  submitQuestion(question, "chat");
                }}
              >
                <textarea
                  className="query-box query-textarea"
                  value={question}
                  onChange={(event) =>
                    setQuestion(event.target.value)
                  }
                  placeholder="Ask about revenue, customers, orders, products or company policies..."
                />

                <div
                  style={{
                    display: "flex",
                    justifyContent: "flex-end",
                    marginTop: 10,
                  }}
                >
                  <button
                    className="button button-primary"
                    type="submit"
                    disabled={loading || !question.trim()}
                  >
                    <Sparkles size={16} />
                    Ask Analyst
                  </button>
                </div>
              </form>
            </>
          )}

          {page === "Data Explorer" && (
            <>
              <div className="eyebrow">DATA / EXPLORER</div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                Explore your data
              </h1>

              <p className="page-subtitle">
                Query business information and inspect structured results.
              </p>

              <div className="page-section">
                <Panel
                  title="Upload CSV dataset"
                  subtitle="Import a CSV file into PostgreSQL and ask natural-language questions about it."
                >
                  {isDemoUser && (
                    <div
                      style={{
                        marginTop: 14,
                        padding: "10px 12px",
                        borderRadius: 8,
                        border: "1px solid #e6dcc8",
                        background: "#fbf8f1",
                        color: "#6e5630",
                        fontSize: 12.5,
                        lineHeight: 1.45,
                      }}
                    >
                      <strong>Shared Recruiter Demo:</strong> Uploads in demo mode are scoped to the
                      shared demo account and may be seen by other visitors using{" "}
                      <em>Try Interactive Demo</em>. Avoid uploading confidential data.
                    </div>
                  )}
                  <form
                    onSubmit={handleCsvUpload}
                    style={{
                      marginTop: 18,
                      display: "flex",
                      flexDirection: "column",
                      gap: 12,
                    }}
                  >
                    <input
                      ref={csvInputRef}
                      type="file"
                      accept=".csv,text/csv"
                      className="sr-only-input"
                      onChange={(event) => {
                        selectCsvFile(event.target.files?.[0] || null);
                      }}
                    />

                    <div
                      style={{
                        display: "flex",
                        alignItems: "center",
                        flexWrap: "wrap",
                        gap: 12,
                      }}
                    >
                      <button
                        type="button"
                        className="button"
                        disabled={uploadingCsv}
                        onClick={() => {
                          setUploadError("");
                          csvInputRef.current?.click();
                        }}
                      >
                        <Table2 size={16} />
                        Choose CSV
                      </button>

                      <span className="muted" style={{ fontSize: 13 }}>
                        {selectedCsvFile
                          ? `Selected: ${selectedCsvFile.name}`
                          : "No file selected"}
                      </span>
                    </div>

                    <input
                      className="query-box"
                      value={customTableName}
                      onChange={(event) =>
                        setCustomTableName(event.target.value)
                      }
                      placeholder="Optional table name (defaults to CSV file name)"
                    />

                    <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
                      <button
                        className="button button-primary"
                        type="submit"
                        disabled={uploadingCsv}
                      >
                        {uploadingCsv ? (
                          <Loader2 size={16} className="animate-spin" />
                        ) : (
                          <Upload size={16} />
                        )}
                        {uploadingCsv ? "Uploading..." : "Upload CSV"}
                      </button>

                      {uploadStatus && (
                        <span className="muted" style={{ fontSize: 12 }}>
                          {uploadStatus}
                        </span>
                      )}
                    </div>
                  </form>

                  {uploadError && (
                    <div
                      className="error-state"
                      style={{ marginTop: 14 }}
                    >
                      {uploadError}
                    </div>
                  )}

                  {uploadResult && (
                    <div
                      style={{
                        marginTop: 16,
                        padding: 14,
                        borderRadius: 8,
                        border: "1px solid #cce3d2",
                        background: "#f2f8f4",
                      }}
                    >
                      <div style={{ fontWeight: 600, color: "#166534" }}>
                        CSV imported successfully
                      </div>
                      <div style={{ marginTop: 8, fontSize: 13 }}>
                        <strong>Table name:</strong>{" "}
                        <code>{uploadResult.table_name}</code> &nbsp;·&nbsp;{" "}
                        <strong>Rows imported:</strong>{" "}
                        {uploadResult.rows_imported}
                      </div>
                      <div style={{ marginTop: 8, fontSize: 13 }}>
                        <strong>Available columns:</strong>
                        <div
                          style={{
                            display: "flex",
                            flexWrap: "wrap",
                            gap: 6,
                            marginTop: 6,
                          }}
                        >
                          {uploadResult.columns.map((col) => (
                            <span
                              key={col.name}
                              className="intent-tag"
                              style={{ marginBottom: 0 }}
                            >
                              {col.name} ({col.type})
                            </span>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}

                  {userUploadedList.length > 0 && (
                    <div style={{ marginTop: 18 }}>
                      <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>
                        Your uploaded datasets (click to switch active dashboard &amp; query context):
                      </div>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                        {userUploadedList.map((ds) => (
                          <div
                            key={ds.id}
                            style={{ display: "inline-flex", alignItems: "center", gap: 4 }}
                          >
                            <button
                              type="button"
                              className={`button ${
                                activeDataset === ds.id || activeDataset === ds.table_name
                                  ? "button-primary"
                                  : ""
                              }`}
                              style={{ minHeight: 34, fontSize: 12 }}
                              onClick={() => handleSelectDataset(ds.id)}
                            >
                              {ds.name} ({ds.row_count} rows)
                            </button>
                            <button
                              type="button"
                              className="button"
                              title={`Delete ${ds.name}`}
                              aria-label={`Delete ${ds.name}`}
                              disabled={deletingUploadedId === ds.id}
                              onClick={() =>
                                setConfirmDeleteUploaded({ id: ds.id, name: ds.name })
                              }
                              style={{ minHeight: 34, padding: "6px 8px", color: "var(--danger)" }}
                            >
                              <Trash2 size={13} />
                            </button>
                          </div>
                        ))}
                        {demoDatasetInfo && (
                          <button
                            type="button"
                            className={`button ${
                              activeDataset === "ecommerce" ? "button-primary" : ""
                            }`}
                            style={{ minHeight: 34, fontSize: 12 }}
                            onClick={() => handleSelectDataset("ecommerce")}
                          >
                            Demo: Original E-Commerce
                          </button>
                        )}
                      </div>
                    </div>
                  )}

                  {isDemoUser && (
                    <div
                      style={{
                        marginTop: 16,
                        paddingTop: 14,
                        borderTop: "1px solid var(--border)",
                        display: "flex",
                        gap: 10,
                        flexWrap: "wrap",
                        alignItems: "center",
                      }}
                    >
                      {demoDatasetInfo ? (
                        <>
                          {userUploadedList.length === 0 && (
                            <button
                              type="button"
                              className={`button ${
                                activeDataset === "ecommerce" ? "button-primary" : ""
                              }`}
                              style={{ minHeight: 34, fontSize: 12 }}
                              onClick={() => handleSelectDataset("ecommerce")}
                            >
                              <Sparkles size={14} />
                              Demo: Original E-Commerce
                            </button>
                          )}
                          <button
                            type="button"
                            className="button"
                            disabled={demoActionBusy}
                            onClick={() => setConfirmDeleteDemoOpen(true)}
                            style={{ minHeight: 34, fontSize: 12, color: "var(--danger)", borderColor: "#e2c2c2" }}
                          >
                            <Trash2 size={14} />
                            Delete Demo Dataset
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          className="button button-primary"
                          disabled={demoActionBusy}
                          onClick={handleRestoreDemoDataset}
                          style={{ minHeight: 34, fontSize: 12 }}
                        >
                          <RotateCcw size={14} />
                          {demoActionBusy ? "Restoring..." : "Restore Demo Dataset"}
                        </button>
                      )}
                    </div>
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title={`New data query · ${activeDatasetLabel}`}
                  subtitle="Describe the information you want to retrieve from the active dataset."
                >
                  <form
                    onSubmit={(event) => {
                      event.preventDefault();
                      submitQuestion(
                        explorerQuestion,
                        "explorer"
                      );
                    }}
                    style={{ marginTop: 18 }}
                  >
                    <input
                      className="query-box"
                      value={explorerQuestion}
                      onChange={(event) =>
                        setExplorerQuestion(event.target.value)
                      }
                      placeholder={
                        activeSuggestedQuestions[0]
                          ? `Example: ${activeSuggestedQuestions[0]}`
                          : "Example: What are the top 10 products by revenue?"
                      }
                    />

                    <button
                      className="button button-primary"
                      style={{ marginTop: 12 }}
                      type="submit"
                      disabled={
                        loading || !explorerQuestion.trim()
                      }
                    >
                      <Search size={16} />
                      Run analysis
                    </button>
                  </form>
                </Panel>
              </div>

              {loading && (
                <p className="loading">
                  Executing query...
                </p>
              )}

              {chatError && (
                <div className="error-state">{chatError}</div>
              )}

              {explorerResult && (
                <div className="page-section">
                  <Panel
                    title="Query response"
                    subtitle={`Detected intent: ${
                      explorerResult.intent || "Unknown"
                    }`}
                  >
                    <AnswerView data={explorerResult} />
                  </Panel>
                </div>
              )}
            </>
          )}

          {page === "Business Insights" && (
            <>
              <div className="eyebrow">
                INTELLIGENCE / BUSINESS INSIGHTS
              </div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                Business insights
              </h1>

              <p className="page-subtitle">
                {!activeDataset
                  ? "Upload a CSV dataset to generate automated statistics, charts, and AI insights."
                  : isUploadedActive
                    ? `Statistical profile, charts, and AI insights for ${activeDatasetLabel} (${activeDataset}).`
                    : "Sample / Demo dataset: revenue, product performance, order activity and customer refunds."}
              </p>

              {!activeDataset ? (
                <div className="page-section">
                  <Panel
                    title={
                      isDemoUser && canRestoreDemo
                        ? "Restore the demo dataset to view Business Insights"
                        : "Upload a dataset to get started"
                    }
                    subtitle="Business Insights automatically generates column statistics, charts, and AI summaries once a dataset is active."
                  >
                    <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 14 }}>
                      <button
                        type="button"
                        className="button button-primary"
                        onClick={() => setPage("Overview")}
                      >
                        <Upload size={16} />
                        Upload CSV dataset
                      </button>
                      {demoDatasetInfo ? (
                        <button
                          type="button"
                          className="button"
                          onClick={() => handleSelectDataset("ecommerce")}
                        >
                          <Sparkles size={16} />
                          Explore Demo Dataset
                        </button>
                      ) : isDemoUser ? (
                        <button
                          type="button"
                          className="button button-primary"
                          disabled={demoActionBusy}
                          onClick={handleRestoreDemoDataset}
                        >
                          <RotateCcw size={16} />
                          {demoActionBusy ? "Restoring..." : "Restore Demo Dataset"}
                        </button>
                      ) : null}
                    </div>
                  </Panel>
                </div>
              ) : isUploadedActive ? (
                <>
                  <div className="kpi-grid">
                    {(datasetOverview?.kpis || []).slice(0, 4).map((metric) => (
                      <div className="kpi-card" key={metric.label}>
                        <div className="kpi-top">
                          <span className="kpi-label">{metric.label}</span>
                        </div>
                        <div className="kpi-value">
                          {formatValue(metric.value)}
                        </div>
                        <div className="kpi-foot">
                          <span>{metric.footnote || activeDataset}</span>
                          <span>—</span>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="page-section">
                    <Panel
                      title="AI-generated dataset insights"
                      subtitle={`Insights derived from ${activeDatasetLabel}`}
                    >
                      {insightsLoading ? (
                        <p className="loading">Generating insights...</p>
                      ) : datasetInsights ? (
                        <p className="chat-content" style={{ marginTop: 12 }}>
                          {datasetInsights}
                        </p>
                      ) : (
                        <p className="muted" style={{ marginTop: 12 }}>
                          No automated insights available for this dataset.
                        </p>
                      )}
                    </Panel>
                  </div>

                  <div className="analytics-grid">
                    <Panel
                      title={datasetOverview?.trend?.title || "Trend overview"}
                      subtitle={datasetOverview?.trend?.subtitle}
                    >
                      {uploadedTrendRows.length ? (
                        <div className="chart-wrap">
                          <ResponsiveContainer width="100%" height={275} minWidth={0}>
                            <AreaChart data={uploadedTrendRows}>
                              <CartesianGrid stroke="#eeece6" vertical={false} />
                              <XAxis
                                dataKey="label"
                                tick={{ fontSize: 11 }}
                                axisLine={false}
                                tickLine={false}
                              />
                              <YAxis
                                tick={{ fontSize: 11 }}
                                axisLine={false}
                                tickLine={false}
                                tickFormatter={(v) => formatValue(v)}
                              />
                              <Tooltip formatter={(v) => formatValue(v)} />
                              <Area
                                type="monotone"
                                dataKey="value"
                                stroke="#166534"
                                strokeWidth={2}
                                fill="#eaf2ec"
                              />
                            </AreaChart>
                          </ResponsiveContainer>
                        </div>
                      ) : (
                        <EmptyChart
                          title="No trend data available"
                          description="No date or secondary breakdown column found."
                        />
                      )}
                    </Panel>

                    <Panel
                      title={
                        datasetOverview?.primary_chart?.title ||
                        "Category breakdown"
                      }
                      subtitle={datasetOverview?.primary_chart?.subtitle}
                    >
                      {uploadedPrimaryRows.length ? (
                        <div className="chart-wrap">
                          <ResponsiveContainer width="100%" height={275} minWidth={0}>
                            <BarChart
                              data={uploadedPrimaryRows}
                              layout="vertical"
                              margin={{ left: 5, right: 12, top: 5, bottom: 5 }}
                            >
                              <CartesianGrid
                                stroke="#eeece6"
                                horizontal={false}
                              />
                              <XAxis
                                type="number"
                                tick={{ fontSize: 10 }}
                                axisLine={false}
                                tickLine={false}
                                tickFormatter={(v) => formatValue(v)}
                              />
                              <YAxis
                                type="category"
                                dataKey="label"
                                width={115}
                                tick={{ fontSize: 10 }}
                                tickFormatter={(v) => {
                                  const s = String(v ?? "");
                                  return s.length > 18 ? `${s.slice(0, 17)}…` : s;
                                }}
                                axisLine={false}
                                tickLine={false}
                              />
                              <Tooltip formatter={(v) => formatValue(v)} />
                              <Bar
                                dataKey="value"
                                fill="#166534"
                                radius={[0, 3, 3, 0]}
                                barSize={19}
                              />
                            </BarChart>
                          </ResponsiveContainer>
                        </div>
                      ) : (
                        <EmptyChart
                          title="No category chart available"
                          description="No chartable columns found."
                        />
                      )}
                    </Panel>
                  </div>

                  <div className="page-section">
                    <Panel
                      title="Column summary statistics"
                      subtitle={`Dynamic schema & statistics for ${activeDataset}`}
                    >
                      {datasetOverview?.column_stats?.length ? (
                        <ResultTable
                          columns={[
                            "column",
                            "type",
                            "non_null_count",
                            "distinct_count",
                            "min",
                            "avg",
                            "max",
                          ]}
                          rows={datasetOverview.column_stats.map((st) => [
                            st.column,
                            st.type,
                            st.non_null_count,
                            st.distinct_count,
                            st.min,
                            st.avg,
                            st.max,
                          ])}
                        />
                      ) : (
                        <p className="muted">No column statistics available.</p>
                      )}
                    </Panel>
                  </div>

                  <div className="page-section">
                    <Panel
                      title="Investigate this dataset"
                      subtitle="Open AI Analyst with a dataset-specific question."
                    >
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          gap: 10,
                          marginTop: 17,
                        }}
                      >
                        {activeSuggestedQuestions.map((item) => (
                          <button
                            key={item}
                            className="button"
                            onClick={() => goToAnalyst(item)}
                          >
                            {item}
                          </button>
                        ))}
                      </div>
                    </Panel>
                  </div>
                </>
              ) : (
                <>

              <div className="kpi-grid">
                {[
                  {
                    label: "Revenue",
                    value: revenueValue,
                    currency: true,
                  },
                  {
                    label: "Average order value",
                    value: averageOrderValue,
                    currency: true,
                  },
                  {
                    label: "Refund amount",
                    value: refundAmountValue,
                    currency: true,
                  },
                  {
                    label: "Total refunds",
                    value: refundValue,
                  },
                ].map((metric) => (
                  <div className="kpi-card" key={metric.label}>
                    <div className="kpi-top">
                      <span className="kpi-label">
                        {metric.label}
                      </span>
                    </div>
                    <div className="kpi-value">
                      {metric.currency
                        ? formatValue(metric.value, true)
                        : formatValue(metric.value)}
                    </div>
                  </div>
                ))}
              </div>

              <div className="analytics-grid">
                <Panel
                  title="Monthly revenue trend"
                  subtitle="Revenue generated across recorded months"
                >
                  {revenueRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height={275}
                        minWidth={0}
                      >
                        <AreaChart data={revenueRows}>
                          <CartesianGrid
                            stroke="#eeece6"
                            vertical={false}
                          />
                          <XAxis
                            dataKey="label"
                            tick={{ fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <YAxis
                            tick={{ fontSize: 11 }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                          />
                          <Area
                            type="monotone"
                            dataKey="value"
                            stroke="#166534"
                            strokeWidth={2}
                            fill="#eaf2ec"
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No revenue data available"
                      description="Revenue analytics will appear when the endpoint is connected."
                    />
                  )}
                </Panel>

                <Panel
                  title="Top-performing products"
                  subtitle="Products ranked by revenue"
                >
                  {productRows.length ? (
                    <div className="chart-wrap">
                      <ResponsiveContainer
                        width="100%"
                        height={275}
                        minWidth={0}
                      >
                        <BarChart
                          data={productRows}
                          layout="vertical"
                          margin={{
                            left: 5,
                            right: 12,
                            top: 5,
                            bottom: 5,
                          }}
                        >
                          <CartesianGrid
                            stroke="#eeece6"
                            horizontal={false}
                          />
                          <XAxis
                            type="number"
                            tick={{ fontSize: 10 }}
                            axisLine={false}
                            tickLine={false}
                            tickFormatter={(value) =>
                              formatValue(value)
                            }
                          />
                          <YAxis
                            type="category"
                            dataKey="label"
                            width={115}
                            tick={{ fontSize: 10 }}
                            axisLine={false}
                            tickLine={false}
                          />
                          <Tooltip
                            formatter={(value) =>
                              formatValue(value, true)
                            }
                          />
                          <Bar
                            dataKey="value"
                            fill="#166534"
                            radius={[0, 3, 3, 0]}
                            barSize={19}
                          />
                        </BarChart>
                      </ResponsiveContainer>
                    </div>
                  ) : (
                    <EmptyChart
                      title="No product data available"
                      description="Product analytics will appear here."
                    />
                  )}
                </Panel>
              </div>

              <div className="lower-grid">
                <Panel
                  title="Order status analysis"
                  subtitle="Distribution of recorded orders by status"
                >
                  {getRows(orders).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(orders)[0])}
                      rows={getRows(orders).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No order analytics available"
                      description="Order status data will appear here."
                    />
                  )}
                </Panel>

                <Panel
                  title="Refund reason analysis"
                  subtitle="Refund count and amount grouped by reason"
                >
                  {getRows(refunds).length ? (
                    <ResultTable
                      columns={Object.keys(getRows(refunds)[0])}
                      rows={getRows(refunds).map((row: any) =>
                        Object.values(row)
                      )}
                    />
                  ) : (
                    <EmptyChart
                      title="No refund analytics available"
                      description="Refund breakdown data will appear here."
                    />
                  )}
                </Panel>
              </div>

              <div className="page-section">
                <Panel
                  title="Investigate a business question"
                  subtitle="Use the AI Analyst to explore a pattern in more detail."
                >
                  <div
                    style={{
                      display: "flex",
                      flexWrap: "wrap",
                      gap: 10,
                      marginTop: 17,
                    }}
                  >
                    {[
                      "Which products generate the highest revenue?",
                      "What are the main reasons for customer refunds?",
                      "Which order statuses are most common?",
                      "What is the average order value?",
                    ].map((item) => (
                      <button
                        key={item}
                        className="button"
                        onClick={() => goToAnalyst(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                </Panel>
              </div>
              </>
              )}
            </>
          )}

          {page === "System Information" && (
            <>
              <div className="eyebrow">
                PLATFORM / SYSTEM INFORMATION
              </div>

              <h1
                className="page-title"
                style={{ marginTop: 17 }}
              >
                System information
              </h1>

              <p className="page-subtitle">
                Application health and technology stack.
              </p>

              <div className="page-section system-grid">
                <div className="system-item">
                  <div className="system-label">
                    FastAPI backend
                  </div>
                  <div className="system-value">
                    {online ? "Connected" : "Disconnected"}
                  </div>
                </div>

                <div className="system-item">
                  <div className="system-label">Backend URL</div>
                  <div
                    className="system-value"
                    style={{ fontSize: 12 }}
                  >
                    {API_URL}
                  </div>
                </div>

                <div className="system-item">
                  <div className="system-label">Active dataset</div>
                  <div className="system-value">{activeDatasetLabel}</div>
                </div>

                <div className="system-item">
                  <div className="system-label">Available datasets</div>
                  <div className="system-value">{datasets.length || 1}</div>
                </div>
              </div>

              <div className="page-section">
                <Panel
                  title="Technology stack"
                  subtitle="Components used by the Datrix platform"
                >
                  {[
                    ["Frontend", "Next.js / TypeScript"],
                    ["Backend", "Python / FastAPI"],
                    ["Database", "PostgreSQL"],
                    ["Language model", "Gemini-3.5 Flash"],
                    ["Retrieval", "FAISS"],
                    ["Embeddings", "all-MiniLM-L6-v2"],
                    ["Visualization", "Recharts"],
                    ["AI architecture", "Text-to-SQL / RAG / Hybrid"],
                  ].map(([name, value]) => (
                    <div
                      key={name}
                      style={{
                        display: "flex",
                        justifyContent: "space-between",
                        padding: "14px 0",
                        borderBottom: "1px solid #f0eee9",
                        gap: 15,
                      }}
                    >
                      <span className="muted">{name}</span>
                      <strong>{value}</strong>
                    </div>
                  ))}
                </Panel>
              </div>

              {systemInfo && (
                <div className="page-section">
                  <Panel
                    title="Backend information"
                    subtitle="Details returned by the system information endpoint"
                  >
                    <pre className="code-block">
                      {JSON.stringify(systemInfo, null, 2)}
                    </pre>
                  </Panel>
                </div>
              )}
            </>
          )}
        </div>

        {confirmDeleteDemoOpen && (
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-demo-title"
            style={{
              position: "fixed",
              inset: 0,
              background: "rgba(24, 24, 22, 0.45)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              padding: 20,
              zIndex: 60,
            }}
          >
            <div
              className="panel"
              style={{ maxWidth: 460, width: "100%", padding: 24, boxShadow: "0 16px 40px rgba(0,0,0,0.16)" }}
            >
              <h2 id="delete-demo-title" className="panel-title" style={{ marginBottom: 8 }}>
                Delete Demo Dataset?
              </h2>
              <p className="panel-description" style={{ fontSize: 13.5, lineHeight: 1.55 }}>
                This will remove <strong>Demo: Original E-Commerce Database</strong> from your demo
                workspace across Overview, Data Explorer, AI Analyst, and Business Insights. The
                underlying shared e-commerce data will remain intact, and you can bring it back
                anytime using <strong>Restore Demo Dataset</strong>.
              </p>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 20 }}>
                <button
                  type="button"
                  className="button"
                  disabled={demoActionBusy}
                  onClick={() => setConfirmDeleteDemoOpen(false)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={demoActionBusy}
                  onClick={handleDeleteDemoDataset}
                  style={{
                    background: "var(--danger)",
                    borderColor: "var(--danger)",
                    color: "white",
                  }}
                >
                  {demoActionBusy ? "Removing..." : "Confirm Delete Demo Dataset"}
                </button>
              </div>
            </div>
          </div>
        )}

        {confirmDeleteUploaded && (
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="delete-uploaded-title"
            style={{
              position: "fixed",
              inset: 0,
              background: "rgba(24, 24, 22, 0.45)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              padding: 20,
              zIndex: 60,
            }}
          >
            <div
              className="panel"
              style={{ maxWidth: 460, width: "100%", padding: 24, boxShadow: "0 16px 40px rgba(0,0,0,0.16)" }}
            >
              <h2 id="delete-uploaded-title" className="panel-title" style={{ marginBottom: 8 }}>
                Delete Uploaded Dataset?
              </h2>
              <p className="panel-description" style={{ fontSize: 13.5, lineHeight: 1.55 }}>
                This will permanently remove your uploaded dataset{" "}
                <strong>{confirmDeleteUploaded.name}</strong> and its database table. Other users&apos;
                data and the shared demo dataset will not be affected.
              </p>
              <div style={{ display: "flex", justifyContent: "flex-end", gap: 10, marginTop: 20 }}>
                <button
                  type="button"
                  className="button"
                  disabled={Boolean(deletingUploadedId)}
                  onClick={() => setConfirmDeleteUploaded(null)}
                >
                  Cancel
                </button>
                <button
                  type="button"
                  className="button"
                  disabled={Boolean(deletingUploadedId)}
                  onClick={() => handleDeleteUploadedDataset(confirmDeleteUploaded)}
                  style={{
                    background: "var(--danger)",
                    borderColor: "var(--danger)",
                    color: "white",
                  }}
                >
                  {deletingUploadedId ? "Deleting..." : "Confirm Delete"}
                </button>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
