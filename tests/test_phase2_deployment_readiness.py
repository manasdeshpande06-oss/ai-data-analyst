"""Phase 2 deployment readiness tests for datrix-api (Vercel + Neon)."""

import json
import os
import subprocess
import sys
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg2
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class TestVercelBackendConfig(unittest.TestCase):
    def test_vercel_json_fastapi_and_exclusions(self):
        vercel_cfg = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        self.assertEqual(vercel_cfg.get("framework"), "fastapi")
        fn_cfg = vercel_cfg["functions"]["app/main.py"]
        self.assertEqual(fn_cfg["maxDuration"], 300)
        excludes = fn_cfg["excludeFiles"]
        for expected in (
            "frontend/**",
            "tests/**",
            "evaluation/**",
            "screenshots/**",
            "**/.env",
            "package.json",
            "requirements.txt",
            "requirements-lock.txt",
        ):
            self.assertIn(expected, excludes)
        self.assertNotIn("vector_db/**", excludes)
        self.assertNotIn("documents/**", excludes)

    def test_pyproject_cpu_pytorch_and_dependency_parity(self):
        py_cfg = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(py_cfg["project"]["requires-python"], ">=3.12,<3.13")
        self.assertEqual(py_cfg["tool"]["vercel"]["entrypoint"], "app.main:app")
        uv_cfg = py_cfg["tool"]["uv"]
        self.assertIn("sys_platform == 'linux' and platform_machine == 'x86_64'", uv_cfg["environments"])
        self.assertIn("sys_platform == 'darwin' and platform_machine == 'arm64'", uv_cfg["environments"])
        self.assertIn("sys_platform == 'linux' and platform_machine == 'x86_64'", uv_cfg["required-environments"])

        indexes = uv_cfg["index"]
        self.assertTrue(any(
            idx["name"] == "pytorch-cpu"
            and idx["url"] == "https://download.pytorch.org/whl/cpu"
            and idx["explicit"] is True
            for idx in indexes
        ))
        torch_sources = uv_cfg["sources"]["torch"]
        self.assertTrue(any(
            src["index"] == "pytorch-cpu" and "linux" in src["marker"]
            for src in torch_sources
        ))

        req_pkgs = [
            line.strip()
            for line in (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        deps = [dep.split(";")[0].strip() for dep in py_cfg["project"]["dependencies"]]
        for pkg in req_pkgs:
            self.assertIn(pkg, deps)
        self.assertIn("torch", deps)

    def test_uv_lock_linux_cpu_only_and_macos_arm64(self):
        lock_path = PROJECT_ROOT / "uv.lock"
        self.assertTrue(lock_path.is_file(), "uv.lock must exist for deterministic Vercel builds")
        lock_data = tomllib.loads(lock_path.read_text(encoding="utf-8"))
        packages = lock_data.get("package", [])
        pkg_names = [pkg["name"].lower() for pkg in packages]
        for forbidden in ("nvidia", "cuda", "triton"):
            matches = [n for n in pkg_names if forbidden in n]
            self.assertEqual(matches, [], f"Unexpected GPU dependency in uv.lock: {matches}")

        torch_entries = [pkg for pkg in packages if pkg["name"] == "torch"]
        linux_cpu_entries = [
            pkg for pkg in torch_entries
            if "+cpu" in pkg.get("version", "")
            and pkg.get("source", {}).get("registry") == "https://download.pytorch.org/whl/cpu"
        ]
        macos_entries = [
            pkg for pkg in torch_entries
            if "+cpu" not in pkg.get("version", "")
            and any("macosx" in w.get("url", "") and "arm64" in w.get("url", "") for w in pkg.get("wheels", []))
        ]
        self.assertTrue(linux_cpu_entries, "uv.lock must pin Linux x86_64 CPU-only PyTorch")
        self.assertTrue(macos_entries, "uv.lock must preserve macOS ARM64 PyTorch resolution")

    def test_vercelignore_and_tracked_faiss_assets(self):
        ignore_lines = {
            line.strip()
            for line in (PROJECT_ROOT / ".vercelignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        for required_ignore in (
            "tests/",
            "evaluation/",
            "screenshots/",
            ".venv/",
            ".env",
            "app/.env",
            "requirements.txt",
            "requirements-lock.txt",
            "/package.json",
            "/package-lock.json",
        ):
            self.assertIn(required_ignore, ignore_lines)
        for forbidden_ignore in (
            "pyproject.toml",
            "uv.lock",
            "vector_db/",
            "documents/",
            "frontend/",
            "package.json",
            "package-lock.json",
            "frontend/package.json",
            "frontend/package-lock.json",
        ):
            self.assertNotIn(forbidden_ignore, ignore_lines)

        for asset in ("vector_db/documents.index", "vector_db/metadata.pkl"):
            self.assertTrue((PROJECT_ROOT / asset).is_file(), f"Missing FAISS asset: {asset}")
            ls_proc = subprocess.run(
                ["git", "ls-files", "--error-unmatch", asset],
                cwd=str(PROJECT_ROOT),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(ls_proc.returncode, 0, msg=f"{asset} must be tracked by Git: {ls_proc.stderr}")

    def test_vercelignore_allows_frontend_nextjs_files_only(self):
        import fnmatch
        from pathlib import PurePosixPath

        rules = [
            line.strip()
            for line in (PROJECT_ROOT / ".vercelignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]

        def is_ignored(rel_path: str) -> bool:
            ignored = False
            path = PurePosixPath(rel_path)
            parts = path.parts
            for raw_rule in rules:
                negate = raw_rule.startswith("!")
                pattern = raw_rule[1:] if negate else raw_rule
                anchored = pattern.startswith("/")
                dir_only = pattern.endswith("/")
                pattern = pattern.strip("/")
                if not pattern:
                    continue

                if anchored or "/" in pattern:
                    # Match full path or directory prefix
                    matched = fnmatch.fnmatch(rel_path, pattern) or any(
                        fnmatch.fnmatch("/".join(parts[:i]), pattern)
                        for i in range(1, len(parts) + (0 if dir_only else 1))
                    )
                elif dir_only:
                    matched = any(fnmatch.fnmatch(part, pattern) for part in parts[:-1])
                else:
                    matched = any(fnmatch.fnmatch(part, pattern) for part in parts)

                if matched:
                    ignored = not negate
            return ignored

        for frontend_file in (
            "frontend/package.json",
            "frontend/package-lock.json",
            "frontend/vercel.json",
            "frontend/tsconfig.json",
            "frontend/app/layout.tsx",
            "frontend/app/page.tsx",
        ):
            self.assertTrue((PROJECT_ROOT / frontend_file).is_file(), f"Missing {frontend_file}")
            self.assertFalse(is_ignored(frontend_file), f"{frontend_file} must not be excluded by .vercelignore")

        for excluded_path in (
            "package.json",
            "package-lock.json",
            "requirements.txt",
            "requirements-lock.txt",
            "tests/test_phase2_deployment_readiness.py",
            ".env",
            "app/.env",
            "frontend/.env.local",
        ):
            self.assertTrue(is_ignored(excluded_path), f"{excluded_path} should remain excluded by .vercelignore")

        root_vercel = json.loads((PROJECT_ROOT / "vercel.json").read_text(encoding="utf-8"))
        frontend_vercel = json.loads((PROJECT_ROOT / "frontend" / "vercel.json").read_text(encoding="utf-8"))
        self.assertIn("frontend/**", root_vercel["functions"]["app/main.py"]["excludeFiles"])
        self.assertEqual(frontend_vercel.get("framework"), "nextjs")


class TestHealthAndTransactionScopedPooling(unittest.TestCase):
    def test_health_endpoint_isolated_from_db_and_embeddings(self):
        import app.main
        import app.vector_store as vs

        orig_model = vs._EMBEDDING_MODEL
        vs._EMBEDDING_MODEL = None
        try:
            client = TestClient(app.main.app)
            with patch("app.schema_inspector.get_connection", side_effect=AssertionError("DB must not be called on /")), \
                 patch("app.auth.get_auth_connection", side_effect=AssertionError("Auth DB must not be called on /")):
                resp = client.get("/")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json(), {"message": "AI Data Analyst API is running!", "status": "healthy"})
            self.assertIsNone(vs._EMBEDDING_MODEL)
        finally:
            vs._EMBEDDING_MODEL = orig_model

    def test_pool_bounds_env_configuration_and_guards(self):
        from app import schema_inspector

        with patch("app.schema_inspector._load_env_files"):
            with patch.dict(os.environ, {"DB_POOL_MINCONN": "", "DB_POOL_MAXCONN": ""}):
                self.assertEqual(schema_inspector.get_db_pool_bounds(), (1, 8))

            with patch.dict(os.environ, {"DB_POOL_MINCONN": "0", "DB_POOL_MAXCONN": "3"}):
                self.assertEqual(schema_inspector.get_db_pool_bounds(), (0, 3))

            with patch.dict(os.environ, {"DB_POOL_MINCONN": "5", "DB_POOL_MAXCONN": "2"}):
                self.assertEqual(schema_inspector.get_db_pool_bounds(), (2, 2))

            with patch.dict(os.environ, {"DB_POOL_MINCONN": "bad", "DB_POOL_MAXCONN": "0"}):
                self.assertEqual(schema_inspector.get_db_pool_bounds(), (1, 1))

    def test_live_connection_uses_transaction_scoped_readonly_only(self):
        from app import schema_inspector

        try:
            wrapped = schema_inspector.get_connection()
        except Exception as exc:
            self.skipTest(f"Local PostgreSQL unavailable: {exc}")

        raw_conn = wrapped._conn
        try:
            with wrapped.cursor() as cur:
                cur.execute("SHOW transaction_read_only")
                self.assertEqual(cur.fetchone()[0], "on")
                with self.assertRaises(psycopg2.Error):
                    cur.execute("CREATE TEMP TABLE _phase2_ro_check (id INT)")
        finally:
            wrapped.close()

        # Verify next fresh transaction on the underlying pooled socket is not stuck in session read-only
        try:
            raw_conn.rollback()
            with raw_conn.cursor() as cur:
                cur.execute("SHOW transaction_read_only")
                self.assertEqual(cur.fetchone()[0], "off")
        finally:
            raw_conn.rollback()


if __name__ == "__main__":
    unittest.main()

