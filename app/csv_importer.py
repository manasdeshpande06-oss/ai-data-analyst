import codecs
import csv
import io
import logging
import os
import re
import tempfile
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from psycopg2 import sql
from psycopg2.extras import execute_values

from app.schema_inspector import (
    get_db_connect_timeout,
    invalidate_schema_cache,
    resolve_db_sslmode,
)

load_dotenv()

logger = logging.getLogger(__name__)

UPLOAD_SCHEMA = "uploaded"
TABLE_PREFIX = "uploaded_"
READONLY_ROLE = "ai_analyst_readonly"

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ROW_COUNT = 100_000
MAX_COLUMN_COUNT = 100
CHUNK_SIZE = 64 * 1024
INSERT_BATCH_SIZE = 1000
MAX_IDENTIFIER_LENGTH = 63

INT32_MIN = -2_147_483_648
INT32_MAX = 2_147_483_647
INT64_MIN = -9_223_372_036_854_775_808
INT64_MAX = 9_223_372_036_854_775_807

ALLOWED_CONTENT_TYPES = {
    "",
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
    "application/octet-stream",
}

MISSING_INFERENCE_TOKENS = {"", "null", "na", "n/a", "nan", "none"}

RESERVED_SQL_KEYWORDS = {
    "all", "analyse", "analyze", "and", "any", "array", "as", "asc",
    "asymmetric", "authorization", "between", "binary", "both", "case",
    "cast", "check", "collate", "column", "concurrently", "constraint",
    "create", "cross", "current_catalog", "current_date", "current_role",
    "current_schema", "current_time", "current_timestamp", "current_user",
    "default", "deferrable", "desc", "distinct", "do", "else", "end",
    "except", "false", "fetch", "for", "foreign", "freeze", "from", "full",
    "grant", "group", "having", "ilike", "in", "index", "initially", "inner",
    "intersect", "into", "is", "isnull", "join", "key", "leading", "left",
    "like", "limit", "localtime", "localtimestamp", "natural", "not",
    "notnull", "null", "offset", "on", "only", "or", "order", "outer",
    "overlaps", "placing", "primary", "references", "returning", "right",
    "select", "session_user", "similar", "some", "symmetric", "table",
    "tablesample", "then", "to", "trailing", "true", "union", "unique",
    "user", "using", "variadic", "verbose", "when", "where", "window",
    "with", "date", "time", "timestamp", "row", "rows", "values",
}

TEXT_IDENTIFIER_PATTERN = re.compile(
    r"(^|_)(phone|mobile|tel|telephone|fax|zip|zipcode|postal|pincode|"
    r"ssn|passport|license|card_no|card_number|account_no|account_number|"
    r"tracking|sku|upc|ean|isbn|barcode|serial_no|serial_number|code)(_|$)"
)

LEADING_ZERO_NUMBER_RE = re.compile(r"^[+-]?0\d+(?:\.\d+)?$")
INTEGER_RE = re.compile(r"^[+-]?\d+$")
DECIMAL_RE = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)$")

DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y/%m/%d",
    "%d-%b-%Y",
    "%d %b %Y",
    "%b %d, %Y",
    "%d-%B-%Y",
    "%d %B %Y",
    "%B %d, %Y",
)

TIMESTAMP_FORMATS = (
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
)

ISO_YYYY_PREFIX_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]")

# Format families used for whole-column disambiguation in Pass 1 and exact parsing in Pass 2.
DATE_FORMAT_FAMILIES: dict[str, dict[str, tuple[str, ...]]] = {
    "ISO_AND_NAMED": {
        "date": DATE_FORMATS,
        "timestamp": TIMESTAMP_FORMATS,
    },
    "MDY_SLASH": {
        "date": ("%m/%d/%Y",),
        "timestamp": ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M"),
    },
    "DMY_SLASH": {
        "date": ("%d/%m/%Y",),
        "timestamp": ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M"),
    },
    "MDY_DASH": {
        "date": ("%m-%d-%Y",),
        "timestamp": ("%m-%d-%Y %H:%M:%S", "%m-%d-%Y %H:%M"),
    },
    "DMY_DASH": {
        "date": ("%d-%m-%Y",),
        "timestamp": ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M"),
    },
}


class CSVUploadError(Exception):
    """Domain error raised for invalid CSV uploads or ingestion failures."""

    def __init__(self, detail: str, status_code: int = 400):
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def _get_ingest_db_config():
    project_root = Path(__file__).resolve().parent.parent
    load_dotenv(project_root / ".env", override=False)
    load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

    password = os.getenv("DB_INGEST_PASSWORD")
    if not password:
        raise CSVUploadError(
            "CSV ingestion is not configured. Set DB_INGEST_PASSWORD in your environment.",
            status_code=503,
        )

    host = (os.getenv("DB_HOST") or "").strip() or "localhost"
    port_raw = (os.getenv("DB_PORT") or "").strip() or "5432"
    config = {
        "host": host,
        "port": int(port_raw),
        "database": (os.getenv("DB_NAME") or "").strip() or "ai_analyst",
        "user": (os.getenv("DB_INGEST_USER") or "").strip() or "ai_analyst_ingest",
        "password": password,
        "connect_timeout": get_db_connect_timeout(),
    }
    sslmode = resolve_db_sslmode(host)
    if sslmode:
        config["sslmode"] = sslmode
    return config


def get_ingest_connection():
    """Open a database connection using the restricted ingestion role."""
    config = _get_ingest_db_config()
    try:
        return psycopg2.connect(**config)
    except psycopg2.Error as exc:
        logger.error("Failed to connect to PostgreSQL for CSV ingestion: %s", type(exc).__name__)
        raise CSVUploadError(
            "Unable to connect to the database for CSV ingestion. "
            "Verify that DB_INGEST_PASSWORD is valid and setup_ingest_role.sql has been executed.",
            status_code=503,
        ) from exc


def sanitize_column_name(raw_name: str) -> str:
    """Normalize a raw CSV column header into a safe PostgreSQL identifier."""
    if raw_name is None or not raw_name.strip():
        raise CSVUploadError("CSV contains an empty column name.")

    cleaned = re.sub(r"[^a-z0-9]+", "_", raw_name.strip().lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")

    if not cleaned:
        raise CSVUploadError(
            f"Column name '{raw_name.strip()}' contains no valid alphanumeric characters."
        )

    if cleaned[0].isdigit():
        cleaned = f"col_{cleaned}"

    if cleaned in RESERVED_SQL_KEYWORDS:
        cleaned = f"{cleaned}_col"

    return cleaned[:MAX_IDENTIFIER_LENGTH].rstrip("_") or "col"


def normalize_columns(raw_headers: list[str]) -> list[str]:
    """Validate and normalize all CSV column headers."""
    if not raw_headers:
        raise CSVUploadError("CSV file has no header columns.")

    if len(raw_headers) > MAX_COLUMN_COUNT:
        raise CSVUploadError(
            f"CSV exceeds maximum supported column count of {MAX_COLUMN_COUNT}."
        )

    normalized = []
    seen = set()

    for header in raw_headers:
        col_name = sanitize_column_name(header)
        if col_name in seen:
            raise CSVUploadError(
                f"CSV contains duplicate column name '{col_name}' after normalization."
            )
        seen.add(col_name)
        normalized.append(col_name)

    return normalized


def normalize_table_name(filename: str | None, custom_table_name: str | None = None) -> str:
    """Build a safe, prefixed table name inside the uploaded namespace."""
    source_name = custom_table_name.strip() if custom_table_name and custom_table_name.strip() else None

    if not source_name:
        if not filename:
            raise CSVUploadError("Missing filename for uploaded CSV.")
        source_name = Path(filename).stem

    cleaned = re.sub(r"[^a-z0-9]+", "_", source_name.lower())
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")

    if cleaned.startswith(TABLE_PREFIX):
        cleaned = cleaned[len(TABLE_PREFIX):].strip("_")

    if not cleaned:
        cleaned = "dataset"

    prefixed = f"{TABLE_PREFIX}{cleaned}"
    return prefixed[:MAX_IDENTIFIER_LENGTH].rstrip("_")


def is_text_locked_column(column_name: str) -> bool:
    """Return True if column name represents a string identifier that should remain TEXT."""
    return bool(TEXT_IDENTIFIER_PATTERN.search(column_name))


def _parse_date(value: str, formats: tuple[str, ...] = DATE_FORMATS) -> date | None:
    if not any(sep in value for sep in ("-", "/", " ")):
        return None
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _parse_timestamp(
    value: str,
    formats: tuple[str, ...] = TIMESTAMP_FORMATS,
    allow_iso_fallback: bool = True,
) -> datetime | None:
    if ":" not in value or not any(sep in value for sep in ("-", "/")):
        return None
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    if allow_iso_fallback and ISO_YYYY_PREFIX_RE.match(value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None
    return None


def _match_date_families(raw_value: str) -> dict[str, str]:
    """Return compatible {family_name: 'DATE' | 'TIMESTAMP'} matches for a scalar cell."""
    stripped = raw_value.strip()
    if (
        not stripped
        or stripped.lower() in MISSING_INFERENCE_TOKENS
        or stripped.lower() in ("true", "false")
        or LEADING_ZERO_NUMBER_RE.match(stripped)
        or INTEGER_RE.match(stripped)
        or DECIMAL_RE.match(stripped)
    ):
        return {}

    matches: dict[str, str] = {}
    for family_name, spec in DATE_FORMAT_FAMILIES.items():
        if _parse_date(stripped, spec["date"]) is not None:
            matches[family_name] = "DATE"
        elif _parse_timestamp(
            stripped,
            spec["timestamp"],
            allow_iso_fallback=(family_name == "ISO_AND_NAMED"),
        ) is not None:
            matches[family_name] = "TIMESTAMP"
    return matches


def _infer_cell_type(raw_value: str) -> str | None:
    """Infer the PostgreSQL type candidate for a single non-empty CSV cell."""
    stripped = raw_value.strip()
    if stripped.lower() in MISSING_INFERENCE_TOKENS:
        return None

    lowered = stripped.lower()
    if lowered in ("true", "false"):
        return "BOOLEAN"

    if LEADING_ZERO_NUMBER_RE.match(stripped):
        return "TEXT"

    if INTEGER_RE.match(stripped):
        try:
            val = int(stripped)
        except ValueError:
            return "TEXT"
        if INT32_MIN <= val <= INT32_MAX:
            return "INTEGER"
        if INT64_MIN <= val <= INT64_MAX:
            return "BIGINT"
        return "TEXT"

    if DECIMAL_RE.match(stripped):
        try:
            dec = Decimal(stripped)
            if dec.is_finite():
                return "NUMERIC"
        except InvalidOperation:
            pass
        return "TEXT"

    if _parse_date(stripped) is not None:
        return "DATE"

    if _parse_timestamp(stripped) is not None:
        return "TIMESTAMP"

    return "TEXT"


def _widen_type(current: str | None, candidate: str | None) -> str | None:
    """Combine two inferred PostgreSQL column types safely."""
    if candidate is None:
        return current
    if current is None:
        return candidate
    if current == candidate:
        return current

    numeric_order = {"INTEGER": 1, "BIGINT": 2, "NUMERIC": 3}
    if current in numeric_order and candidate in numeric_order:
        return current if numeric_order[current] >= numeric_order[candidate] else candidate

    if {current, candidate} == {"DATE", "TIMESTAMP"}:
        return "TIMESTAMP"

    return "TEXT"


def _convert_cell(
    raw_value: str,
    pg_type: str,
    date_family: str | None = None,
):
    """Convert a raw CSV cell string into a typed Python value for psycopg2."""
    if raw_value is None:
        return None

    stripped = raw_value.strip()
    if stripped == "":
        return None

    if pg_type == "TEXT":
        return raw_value.strip()

    if stripped.lower() in MISSING_INFERENCE_TOKENS:
        return None

    if pg_type == "BOOLEAN":
        lowered = stripped.lower()
        if lowered == "true":
            return True
        if lowered == "false":
            return False
        raise ValueError("Invalid boolean value")

    if pg_type in ("INTEGER", "BIGINT"):
        return int(stripped)

    if pg_type == "NUMERIC":
        return Decimal(stripped)

    family_spec = DATE_FORMAT_FAMILIES.get(date_family or "ISO_AND_NAMED", DATE_FORMAT_FAMILIES["ISO_AND_NAMED"])
    allow_iso = (date_family or "ISO_AND_NAMED") == "ISO_AND_NAMED"

    if pg_type == "DATE":
        parsed = _parse_date(stripped, family_spec["date"])
        if parsed is None:
            raise ValueError("Invalid date value")
        return parsed

    if pg_type == "TIMESTAMP":
        parsed_ts = _parse_timestamp(
            stripped,
            family_spec["timestamp"],
            allow_iso_fallback=allow_iso,
        )
        if parsed_ts is not None:
            return parsed_ts
        parsed_d = _parse_date(stripped, family_spec["date"])
        if parsed_d is not None:
            return datetime(parsed_d.year, parsed_d.month, parsed_d.day)
        raise ValueError("Invalid timestamp value")

    return stripped


def _validate_upload_metadata(filename: str | None, content_type: str | None):
    if not filename or not filename.lower().endswith(".csv"):
        raise CSVUploadError("Only .csv files are supported.")

    normalized_ct = (content_type or "").split(";")[0].strip().lower()
    if normalized_ct and normalized_ct not in ALLOWED_CONTENT_TYPES:
        raise CSVUploadError("Unsupported file content type. Please upload a valid CSV file.")


def _spool_and_validate_stream(file_obj) -> tempfile.SpooledTemporaryFile:
    """Stream uploaded bytes into a bounded temporary file while validating size and encoding."""
    spooled = tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b")
    total_bytes = 0
    decoder = codecs.getincrementaldecoder("utf-8")()

    try:
        while True:
            chunk = file_obj.read(CHUNK_SIZE)
            if not chunk:
                break

            total_bytes += len(chunk)
            if total_bytes > MAX_FILE_SIZE_BYTES:
                raise CSVUploadError(
                    f"CSV file exceeds maximum allowed size of {MAX_FILE_SIZE_BYTES // (1024 * 1024)} MB.",
                    status_code=413,
                )

            if b"\x00" in chunk:
                raise CSVUploadError("Invalid CSV file: binary content detected.")

            try:
                decoder.decode(chunk, final=False)
            except UnicodeDecodeError as exc:
                raise CSVUploadError(
                    "CSV file must be valid UTF-8 encoded text."
                ) from exc

            spooled.write(chunk)

        try:
            decoder.decode(b"", final=True)
        except UnicodeDecodeError as exc:
            raise CSVUploadError("CSV file must be valid UTF-8 encoded text.") from exc

        if total_bytes == 0:
            raise CSVUploadError("Uploaded CSV file is empty.")

        spooled.seek(0)
        return spooled
    except Exception:
        spooled.close()
        raise


def analyze_csv_stream_with_formats(
    binary_file,
) -> tuple[list[str], list[str], int, list[str | None]]:
    """
    First pass over the CSV stream:
    validate headers, row structure, row limits, infer PostgreSQL column types,
    and perform column-wide disambiguation for date/timestamp formats.
    """
    binary_file.seek(0)
    text_stream = io.TextIOWrapper(binary_file, encoding="utf-8-sig", newline="")

    try:
        reader = csv.reader(text_stream)
        try:
            raw_headers = next(reader)
        except StopIteration as exc:
            raise CSVUploadError("Uploaded CSV file is empty.") from exc

        columns = normalize_columns(raw_headers)
        num_cols = len(columns)

        inferred_types: list[str | None] = [
            "TEXT" if is_text_locked_column(col) else None
            for col in columns
        ]
        # None = no date/timestamp cells observed yet; set = remaining compatible format families
        column_date_families: list[set[str] | None] = [
            set() if inferred_types[idx] == "TEXT" else None
            for idx in range(num_cols)
        ]

        row_count = 0
        try:
            for row in reader:
                if not row or not any(cell.strip() for cell in row):
                    continue

                if len(row) != num_cols:
                    raise CSVUploadError(
                        f"Malformed CSV: row {row_count + 2} has {len(row)} columns, expected {num_cols}."
                    )

                row_count += 1
                if row_count > MAX_ROW_COUNT:
                    raise CSVUploadError(
                        f"CSV exceeds maximum supported row count of {MAX_ROW_COUNT}.",
                        status_code=413,
                    )

                for idx, cell in enumerate(row):
                    if inferred_types[idx] == "TEXT":
                        continue

                    stripped = cell.strip()
                    if stripped.lower() in MISSING_INFERENCE_TOKENS:
                        continue

                    family_matches = _match_date_families(stripped)
                    if family_matches:
                        if inferred_types[idx] in ("BOOLEAN", "INTEGER", "BIGINT", "NUMERIC"):
                            inferred_types[idx] = "TEXT"
                            column_date_families[idx] = set()
                            continue

                        matched_names = set(family_matches.keys())
                        if column_date_families[idx] is None:
                            column_date_families[idx] = matched_names
                        else:
                            column_date_families[idx] = column_date_families[idx] & matched_names

                        if not column_date_families[idx]:
                            inferred_types[idx] = "TEXT"
                            continue

                        cell_kind = (
                            "TIMESTAMP"
                            if any(family_matches[fam] == "TIMESTAMP" for fam in column_date_families[idx])
                            else "DATE"
                        )
                        inferred_types[idx] = _widen_type(inferred_types[idx], cell_kind)
                        continue

                    # Non-date scalar value: if we already accumulated date candidates, widen to TEXT
                    if column_date_families[idx] is not None:
                        inferred_types[idx] = "TEXT"
                        column_date_families[idx] = set()
                        continue

                    cell_type = _infer_cell_type(stripped)
                    inferred_types[idx] = _widen_type(inferred_types[idx], cell_type)
                    if inferred_types[idx] == "TEXT":
                        column_date_families[idx] = set()
        except csv.Error as exc:
            raise CSVUploadError(f"Malformed CSV file: {exc}") from exc

        if row_count == 0:
            raise CSVUploadError("CSV file contains headers but no data rows.")

        final_types: list[str] = []
        resolved_families: list[str | None] = []
        for idx, col_type in enumerate(inferred_types):
            resolved_type = col_type or "TEXT"
            if resolved_type in ("DATE", "TIMESTAMP"):
                families = column_date_families[idx] or set()
                if len(families) == 1:
                    final_types.append(resolved_type)
                    resolved_families.append(next(iter(families)))
                else:
                    # Keep ambiguous or conflicting date formats safely as TEXT instead of guessing
                    final_types.append("TEXT")
                    resolved_families.append(None)
            else:
                final_types.append(resolved_type)
                resolved_families.append(None)

        return columns, final_types, row_count, resolved_families
    finally:
        # Detach wrapper so underlying SpooledTemporaryFile stays open for pass 2
        text_stream.detach()


def analyze_csv_stream(binary_file) -> tuple[list[str], list[str], int]:
    """First pass over the CSV stream returning (columns, col_types, row_count)."""
    columns, final_types, row_count, _ = analyze_csv_stream_with_formats(binary_file)
    return columns, final_types, row_count


def _iter_converted_batches(
    binary_file,
    col_types: list[str],
    num_cols: int,
    date_families: list[str | None] | None = None,
):
    """Yield converted row batches for parameterized PostgreSQL insertion."""
    binary_file.seek(0)
    text_stream = io.TextIOWrapper(binary_file, encoding="utf-8-sig", newline="")

    try:
        reader = csv.reader(text_stream)
        next(reader, None)  # skip header

        batch = []
        for row in reader:
            if not row or not any(cell.strip() for cell in row):
                continue
            if len(row) != num_cols:
                raise CSVUploadError("Malformed CSV detected during import.")

            converted = tuple(
                _convert_cell(
                    cell,
                    col_types[idx],
                    date_family=date_families[idx] if date_families else None,
                )
                for idx, cell in enumerate(row)
            )
            batch.append(converted)

            if len(batch) >= INSERT_BATCH_SIZE:
                yield batch
                batch = []

        if batch:
            yield batch
    finally:
        text_stream.detach()


def ingest_csv_file(
    upload_file,
    custom_table_name: str | None = None,
    owner_user_id: str | None = None,
) -> dict:
    """
    Validate an uploaded FastAPI UploadFile CSV, create a PostgreSQL table in the
    isolated `uploaded` schema, import rows transactionally, enable per-user RLS
    when owned by an authenticated user, and grant SELECT access to ai_analyst_readonly.
    """
    _validate_upload_metadata(upload_file.filename, upload_file.content_type)
    normalized_name = normalize_table_name(upload_file.filename, custom_table_name)

    owner_uuid: str | None = None
    display_name: str | None = None
    if owner_user_id is not None:
        from app.datasets_store import build_user_physical_table_name, humanize_dataset_name

        owner_uuid = str(uuid.UUID(str(owner_user_id)))
        display_name = humanize_dataset_name(normalized_name)
        table_name = build_user_physical_table_name(owner_uuid, normalized_name)
    else:
        table_name = normalized_name

    upload_file.file.seek(0)
    spooled = _spool_and_validate_stream(upload_file.file)
    connection = None

    try:
        columns, col_types, expected_rows, resolved_date_families = analyze_csv_stream_with_formats(spooled)
        connection = get_ingest_connection()
        dataset_id: str | None = None

        with connection.cursor() as cursor:
            if owner_uuid is not None:
                cursor.execute(
                    """
                    SELECT 1
                    FROM app_auth.datasets
                    WHERE owner_user_id = %s
                      AND lower(display_name) = lower(%s)
                      AND status = 'active'
                    LIMIT 1;
                    """,
                    (owner_uuid, display_name),
                )
                if cursor.fetchone() is not None:
                    raise CSVUploadError(
                        f"You already uploaded a dataset named '{display_name}'. "
                        "Please rename your CSV file or provide a different table name.",
                        status_code=409,
                    )

            # Ensure physical table does not already exist in uploaded or public schemas
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.tables
                WHERE table_schema IN (%s, 'public')
                AND table_name = %s;
                """,
                (UPLOAD_SCHEMA, table_name),
            )
            if cursor.fetchone() is not None:
                if owner_uuid is not None:
                    # Append short random suffix on rare physical collision (e.g. truncated long name)
                    suffix = uuid.uuid4().hex[:6]
                    max_base = max(1, MAX_IDENTIFIER_LENGTH - len(suffix) - 1)
                    table_name = f"{table_name[:max_base].rstrip('_')}_{suffix}"
                else:
                    raise CSVUploadError(
                        f"Dataset table '{table_name}' already exists. "
                        "Please rename your CSV file or provide a different table name.",
                        status_code=409,
                    )

            column_defs = sql.SQL(", ").join(
                sql.SQL("{} {}").format(sql.Identifier(col), sql.SQL(pg_type))
                for col, pg_type in zip(columns, col_types)
            )

            create_stmt = sql.SQL("CREATE TABLE {}.{} ({});").format(
                sql.Identifier(UPLOAD_SCHEMA),
                sql.Identifier(table_name),
                column_defs,
            )
            cursor.execute(create_stmt)

            insert_stmt = sql.SQL("INSERT INTO {}.{} ({}) VALUES %s").format(
                sql.Identifier(UPLOAD_SCHEMA),
                sql.Identifier(table_name),
                sql.SQL(", ").join(sql.Identifier(col) for col in columns),
            )

            imported_rows = 0
            for batch in _iter_converted_batches(
                spooled,
                col_types,
                len(columns),
                date_families=resolved_date_families,
            ):
                execute_values(cursor, insert_stmt.as_string(connection), batch)
                imported_rows += len(batch)

            grant_stmt = sql.SQL("GRANT SELECT ON TABLE {}.{} TO {};").format(
                sql.Identifier(UPLOAD_SCHEMA),
                sql.Identifier(table_name),
                sql.Identifier(READONLY_ROLE),
            )
            cursor.execute(grant_stmt)

            if owner_uuid is not None:
                enable_rls_stmt = sql.SQL("ALTER TABLE {}.{} ENABLE ROW LEVEL SECURITY;").format(
                    sql.Identifier(UPLOAD_SCHEMA),
                    sql.Identifier(table_name),
                )
                cursor.execute(enable_rls_stmt)

                policy_stmt = sql.SQL(
                    "CREATE POLICY user_isolation_select ON {}.{} "
                    "FOR SELECT TO {} "
                    "USING (current_setting('app.current_user_id', true) = {} "
                    "OR current_setting('app.current_user_role', true) = 'admin');"
                ).format(
                    sql.Identifier(UPLOAD_SCHEMA),
                    sql.Identifier(table_name),
                    sql.Identifier(READONLY_ROLE),
                    sql.Literal(owner_uuid),
                )
                cursor.execute(policy_stmt)

                dataset_id = str(uuid.uuid4())
                original_filename = Path(upload_file.filename or "dataset.csv").name[:255]
                cursor.execute(
                    """
                    INSERT INTO app_auth.datasets (
                        dataset_id, owner_user_id, display_name, physical_table_name,
                        physical_schema, original_filename, row_count, column_count,
                        dataset_type, status
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'uploaded', 'active');
                    """,
                    (
                        dataset_id,
                        owner_uuid,
                        display_name,
                        table_name,
                        UPLOAD_SCHEMA,
                        original_filename,
                        imported_rows,
                        len(columns),
                    ),
                )

        connection.commit()
        invalidate_schema_cache()

        logger.info(
            "Imported CSV dataset into %s.%s (%d rows, %d columns)",
            UPLOAD_SCHEMA,
            table_name,
            imported_rows,
            len(columns),
        )

        result = {
            "status": "success",
            "schema": UPLOAD_SCHEMA,
            "table_name": table_name,
            "rows_imported": imported_rows,
            "columns": [
                {"name": col, "type": pg_type}
                for col, pg_type in zip(columns, col_types)
            ],
        }
        if dataset_id is not None:
            result["dataset_id"] = dataset_id
            result["display_name"] = display_name
        return result

    except CSVUploadError:
        if connection:
            connection.rollback()
        raise
    except psycopg2.errors.InsufficientPrivilege as exc:
        if connection:
            connection.rollback()
        logger.error("Insufficient privilege during CSV ingestion: %s", type(exc).__name__)
        raise CSVUploadError(
            "Database ingestion role lacks required permissions. "
            "Run database/setup_ingest_role.sql as the database administrator.",
            status_code=503,
        ) from exc
    except psycopg2.Error as exc:
        if connection:
            connection.rollback()
        logger.error("Database error during CSV ingestion: %s", type(exc).__name__)
        raise CSVUploadError(
            "Failed to import CSV dataset into the database.",
            status_code=500,
        ) from exc
    except Exception as exc:
        if connection:
            connection.rollback()
        logger.error("Unexpected error during CSV ingestion: %s", type(exc).__name__)
        raise CSVUploadError(
            "An unexpected error occurred while processing the CSV file.",
            status_code=500,
        ) from exc
    finally:
        if connection:
            connection.close()
        spooled.close()
