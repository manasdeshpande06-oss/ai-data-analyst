"""Authorized dataset registry and multi-user ownership resolution."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import HTTPException, status

from app.auth import get_auth_connection
from app.schema_inspector import inspect_database

DEMO_DATASET_ID = "00000000-0000-0000-0000-000000000001"


def humanize_dataset_name(name: str) -> str:
    """Turn a normalized table name (e.g. uploaded_monthly_sales) into a display label."""
    stripped = name[len("uploaded_"):] if name.startswith("uploaded_") else name
    clean = stripped.replace("_", " ").strip()
    return clean.title() if clean else "Uploaded Dataset"


def build_user_physical_table_name(owner_user_id: str, normalized_table_name: str) -> str:
    """Create a PostgreSQL-safe (<=63 char), non-colliding physical table name per user."""
    uid_hex = uuid.UUID(str(owner_user_id)).hex[:8]
    slug = normalized_table_name
    if slug.startswith("uploaded_"):
        slug = slug[len("uploaded_"):]
    prefix = f"uploaded_u_{uid_hex}_"
    max_slug_len = max(1, 63 - len(prefix))
    truncated_slug = slug[:max_slug_len].rstrip("_") or "dataset"
    return f"{prefix}{truncated_slug}"


def user_context_from_user(current_user: dict[str, Any]) -> dict[str, str]:
    """Extract database RLS session settings context from authenticated user."""
    return {
        "user_id": str(current_user["user_id"]),
        "role": str(current_user.get("role", "user")),
    }


def _row_to_dataset_record(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "dataset_id": str(row[0]),
        "owner_user_id": str(row[1]) if row[1] is not None else None,
        "display_name": row[2],
        "physical_table_name": row[3],
        "physical_schema": row[4],
        "original_filename": row[5],
        "row_count": int(row[6] or 0),
        "column_count": int(row[7] or 0),
        "dataset_type": row[8],
        "status": row[9],
        "created_at": row[10].isoformat() if row[10] else None,
    }


def resolve_authorized_dataset(
    current_user: dict[str, Any],
    dataset_ref: Optional[str],
    allow_none: bool = False,
) -> Optional[dict[str, Any]]:
    """
    Resolve a client-supplied dataset selector (UUID or 'ecommerce') strictly against
    app_auth.datasets ownership rules for current_user.
    """
    ref = (dataset_ref or "").strip()
    if not ref:
        if allow_none:
            return None
        ref = "ecommerce"

    if ref.lower() in {"ecommerce", DEMO_DATASET_ID}:
        conn = get_auth_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                           physical_schema, original_filename, row_count, column_count,
                           dataset_type, status, created_at
                    FROM app_auth.datasets
                    WHERE dataset_id = %s OR (dataset_type = 'demo' AND physical_table_name = 'ecommerce')
                    LIMIT 1
                    """,
                    (DEMO_DATASET_ID,),
                )
                row = cursor.fetchone()
        finally:
            conn.close()

        if row:
            return _row_to_dataset_record(row)
        return {
            "dataset_id": DEMO_DATASET_ID,
            "owner_user_id": None,
            "display_name": "Original E-Commerce Database",
            "physical_table_name": "ecommerce",
            "physical_schema": "public",
            "original_filename": None,
            "row_count": 0,
            "column_count": 0,
            "dataset_type": "demo",
            "status": "active",
            "created_at": None,
        }

    parsed_uuid: Optional[str] = None
    try:
        parsed_uuid = str(uuid.UUID(ref))
    except ValueError:
        parsed_uuid = None

    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            if parsed_uuid:
                cursor.execute(
                    """
                    SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                           physical_schema, original_filename, row_count, column_count,
                           dataset_type, status, created_at
                    FROM app_auth.datasets
                    WHERE dataset_id = %s
                    LIMIT 1
                    """,
                    (parsed_uuid,),
                )
            else:
                cursor.execute(
                    """
                    SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                           physical_schema, original_filename, row_count, column_count,
                           dataset_type, status, created_at
                    FROM app_auth.datasets
                    WHERE physical_table_name = %s
                      AND (owner_user_id = %s OR dataset_type != 'uploaded')
                    LIMIT 1
                    """,
                    (ref, str(current_user["user_id"])),
                )
            row = cursor.fetchone()
    finally:
        conn.close()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        )

    record = _row_to_dataset_record(row)
    ds_type = record["dataset_type"]
    if ds_type == "demo":
        return record
    if ds_type == "legacy":
        if current_user.get("role") != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this legacy dataset.",
            )
        return record
    if ds_type == "uploaded":
        if record["owner_user_id"] != str(current_user["user_id"]):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this dataset.",
            )
        if record["status"] != "active":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Dataset not found.",
            )
        return record

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Unauthorized dataset access.",
    )


def list_user_datasets(current_user: dict[str, Any]) -> list[dict[str, Any]]:
    """Return ONLY datasets the authenticated user is authorized to see."""
    user_id = str(current_user["user_id"])
    user_role = str(current_user.get("role", "user"))

    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                       physical_schema, original_filename, row_count, column_count,
                       dataset_type, status, created_at
                FROM app_auth.datasets
                WHERE (dataset_type = 'uploaded' AND owner_user_id = %s AND status = 'active')
                   OR (dataset_type = 'demo' AND status = 'active')
                   OR (dataset_type = 'legacy' AND %s = 'admin')
                ORDER BY
                    CASE dataset_type
                        WHEN 'uploaded' THEN 0
                        WHEN 'demo' THEN 1
                        ELSE 2
                    END ASC,
                    created_at DESC
                """,
                (user_id, user_role),
            )
            rows = cursor.fetchall()
    finally:
        conn.close()

    schema = inspect_database()
    ecom_tables = [
        (name, info)
        for name, info in schema.items()
        if not (name.startswith("uploaded_") or info.get("schema") == "uploaded")
    ]
    ecom_total_rows = sum(info.get("row_count", 0) for _, info in ecom_tables)

    datasets: list[dict[str, Any]] = []
    for row in rows:
        record = _row_to_dataset_record(row)
        if record["dataset_type"] == "demo":
            datasets.append(
                {
                    "id": "ecommerce",
                    "dataset_id": record["dataset_id"],
                    "name": record["display_name"],
                    "table_name": None,
                    "schema": "public",
                    "type": "ecommerce",
                    "dataset_type": "demo",
                    "row_count": ecom_total_rows or record["row_count"],
                    "table_count": len(ecom_tables),
                    "columns": [],
                    "created_at": record["created_at"],
                }
            )
            continue

        phys = record["physical_table_name"]
        table_info = schema.get(phys, {})
        cols = [
            {"name": col["name"], "type": col["type"]}
            for col in table_info.get("columns", [])
        ]
        datasets.append(
            {
                "id": record["dataset_id"],
                "dataset_id": record["dataset_id"],
                "name": record["display_name"],
                "table_name": phys,
                "schema": record["physical_schema"],
                "type": "uploaded",
                "dataset_type": record["dataset_type"],
                "row_count": record["row_count"] if record["row_count"] is not None else table_info.get("row_count", 0),
                "table_count": 1,
                "columns": cols,
                "created_at": record["created_at"],
            }
        )

    return datasets


def get_authorized_uploaded_tables(current_user: dict[str, Any]) -> set[str]:
    """Return physical table names of uploaded/legacy datasets accessible by current_user."""
    user_id = str(current_user["user_id"])
    user_role = str(current_user.get("role", "user"))
    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT physical_table_name
                FROM app_auth.datasets
                WHERE (dataset_type = 'uploaded' AND owner_user_id = %s AND status = 'active')
                   OR (dataset_type = 'legacy' AND %s = 'admin')
                """,
                (user_id, user_role),
            )
            return {row[0] for row in cursor.fetchall()}
    finally:
        conn.close()

