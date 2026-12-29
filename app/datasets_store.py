"""Authorized dataset registry and multi-user ownership resolution."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import HTTPException, status
import psycopg2
from psycopg2 import sql as pg_sql

from app.auth import get_auth_connection
from app.schema_inspector import inspect_database, invalidate_schema_cache

DEMO_DATASET_ID = "00000000-0000-0000-0000-000000000001"


def is_demo_user(current_user: Optional[dict[str, Any]]) -> bool:
    """Return True when the authenticated user is the restricted demo account."""
    return str((current_user or {}).get("role", "")).lower() == "demo"


def is_demo_dataset_enabled_for_user(current_user: Optional[dict[str, Any]]) -> bool:
    """Check whether the demo dataset is currently enabled for the demo account."""
    if not is_demo_user(current_user):
        return True

    user_id = str(current_user["user_id"])
    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT is_enabled
                FROM app_auth.demo_dataset_access
                WHERE user_id = %s
                LIMIT 1
                """,
                (user_id,),
            )
            row = cursor.fetchone()
        return bool(row[0]) if row is not None else False
    finally:
        conn.close()


def get_demo_dataset_status(current_user: Optional[dict[str, Any]]) -> dict[str, bool]:
    """Return safe demo workspace visibility metadata for the authenticated user."""
    demo = is_demo_user(current_user)
    enabled = is_demo_dataset_enabled_for_user(current_user) if demo else True
    return {
        "is_demo_user": demo,
        "demo_available": enabled,
        "can_restore_demo": demo and (not enabled),
    }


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

    canonical_ref = ref.lower()
    if canonical_ref != "ecommerce":
        try:
            canonical_ref = str(uuid.UUID(ref))
        except ValueError:
            canonical_ref = ref

    if is_demo_user(current_user) and canonical_ref not in {"ecommerce", DEMO_DATASET_ID}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Interactive demo access is restricted to the demo e-commerce dataset.",
        )

    if canonical_ref in {"ecommerce", DEMO_DATASET_ID}:
        if is_demo_user(current_user) and not is_demo_dataset_enabled_for_user(current_user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demo dataset has been removed from this workspace. Restore Demo Dataset to re-enable access.",
            )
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
            record = _row_to_dataset_record(row)
            if record["status"] != "active":
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Demo dataset is currently unavailable.",
                )
            return record
        if is_demo_user(current_user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demo dataset record was not found.",
            )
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
        if is_demo_user(current_user) and not is_demo_dataset_enabled_for_user(current_user):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demo dataset has been removed from this workspace. Restore Demo Dataset to re-enable access.",
            )
        if record["status"] != "active":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Demo dataset is currently unavailable.",
            )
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
    demo_mode = is_demo_user(current_user)
    demo_enabled = is_demo_dataset_enabled_for_user(current_user) if demo_mode else True

    if demo_mode and not demo_enabled:
        return []

    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            if demo_mode:
                cursor.execute(
                    """
                    SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                           physical_schema, original_filename, row_count, column_count,
                           dataset_type, status, created_at
                    FROM app_auth.datasets
                    WHERE dataset_type = 'demo' AND status = 'active'
                    ORDER BY created_at DESC
                    """
                )
            else:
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
    if is_demo_user(current_user):
        return set()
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


def delete_demo_dataset_for_user(current_user: dict[str, Any]) -> dict[str, Any]:
    """Safely unlink the shared demo dataset from the demo account without altering public tables."""
    if not is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the interactive demo workspace can remove the demo dataset link.",
        )

    user_id = str(current_user["user_id"])
    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT dataset_id
                FROM app_auth.datasets
                WHERE dataset_id = %s OR (dataset_type = 'demo' AND physical_table_name = 'ecommerce')
                LIMIT 1
                """,
                (DEMO_DATASET_ID,),
            )
            row = cursor.fetchone()
            target_dataset_id = str(row[0]) if row else DEMO_DATASET_ID

            cursor.execute(
                """
                INSERT INTO app_auth.demo_dataset_access (user_id, dataset_id, is_enabled, updated_at)
                VALUES (%s, %s, FALSE, NOW())
                ON CONFLICT (user_id)
                DO UPDATE SET is_enabled = FALSE, updated_at = NOW()
                """,
                (user_id, target_dataset_id),
            )
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to remove the demo dataset from this workspace.",
        ) from exc
    finally:
        conn.close()

    return {
        "status": "deleted",
        "dataset": "ecommerce",
        "message": "Demo: Original E-Commerce Database was removed from your demo workspace.",
        "demo_status": {
            "is_demo_user": True,
            "demo_available": False,
            "can_restore_demo": True,
        },
    }


def restore_demo_dataset_for_user(current_user: dict[str, Any]) -> dict[str, Any]:
    """Idempotently re-associate the existing shared demo dataset to the demo account."""
    if not is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the interactive demo workspace can restore the demo dataset link.",
        )

    user_id = str(current_user["user_id"])
    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT dataset_id
                FROM app_auth.datasets
                WHERE (dataset_id = %s OR (dataset_type = 'demo' AND physical_table_name = 'ecommerce'))
                  AND status = 'active'
                LIMIT 1
                """,
                (DEMO_DATASET_ID,),
            )
            row = cursor.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Original demo dataset record was not found.",
                )
            target_dataset_id = str(row[0])

            cursor.execute(
                """
                INSERT INTO app_auth.demo_dataset_access (user_id, dataset_id, is_enabled, updated_at)
                VALUES (%s, %s, TRUE, NOW())
                ON CONFLICT (user_id)
                DO UPDATE SET
                    dataset_id = EXCLUDED.dataset_id,
                    is_enabled = TRUE,
                    updated_at = NOW()
                """,
                (user_id, target_dataset_id),
            )
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to restore the demo dataset.",
        ) from exc
    finally:
        conn.close()

    return {
        "status": "restored",
        "dataset": "ecommerce",
        "message": "Demo: Original E-Commerce Database has been restored.",
        "demo_status": {
            "is_demo_user": True,
            "demo_available": True,
            "can_restore_demo": False,
        },
    }


def delete_user_uploaded_dataset(current_user: dict[str, Any], dataset_id: str) -> dict[str, Any]:
    """Delete an uploaded CSV dataset strictly owned by a non-demo authenticated user."""
    if is_demo_user(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo accounts cannot delete physical datasets.",
        )

    raw_ref = (dataset_id or "").strip()
    if raw_ref.lower() in {"ecommerce", DEMO_DATASET_ID}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="The shared demo e-commerce dataset cannot be deleted.",
        )

    try:
        parsed_uuid = str(uuid.UUID(raw_ref))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dataset not found.",
        ) from exc

    user_id = str(current_user["user_id"])
    conn = get_auth_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT dataset_id, owner_user_id, display_name, physical_table_name,
                       physical_schema, dataset_type
                FROM app_auth.datasets
                WHERE dataset_id = %s
                FOR UPDATE
                """,
                (parsed_uuid,),
            )
            row = cursor.fetchone()
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Dataset not found.",
                )

            ds_id, owner_id, display_name, phys_table, phys_schema, ds_type = row
            if ds_type != "uploaded":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Only user-uploaded datasets can be deleted.",
                )
            if str(owner_id) != user_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You do not have permission to delete this dataset.",
                )
            if phys_schema != "uploaded" or not str(phys_table).startswith("uploaded_"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Refusing to drop non-uploaded table.",
                )

            cursor.execute(
                pg_sql.SQL("DROP TABLE IF EXISTS {}.{};").format(
                    pg_sql.Identifier(phys_schema),
                    pg_sql.Identifier(phys_table),
                )
            )
            cursor.execute(
                """
                DELETE FROM app_auth.datasets
                WHERE dataset_id = %s AND owner_user_id = %s AND dataset_type = 'uploaded'
                """,
                (str(ds_id), user_id),
            )
            if cursor.rowcount == 0:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Dataset not found.",
                )
        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except psycopg2.errors.InsufficientPrivilege as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Database role lacks ownership privileges to drop this legacy-owned table.",
        ) from exc
    except Exception as exc:
        conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to delete dataset.",
        ) from exc
    finally:
        conn.close()

    invalidate_schema_cache()
    return {
        "status": "deleted",
        "dataset_id": str(ds_id),
        "display_name": display_name,
        "table_name": phys_table,
        "message": f"Dataset '{display_name}' has been deleted.",
    }

