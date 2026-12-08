"""Phase 5B tests: lazy embedding model loading, thread safety, and HF cache paths."""

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


class TestLazyVectorStoreLoading(unittest.TestCase):
    def setUp(self):
        import app.vector_store as vs
        self._orig_model = vs._EMBEDDING_MODEL
        self._orig_cls = vs.SentenceTransformer
        vs._EMBEDDING_MODEL = None

    def tearDown(self):
        import app.vector_store as vs
        vs._EMBEDDING_MODEL = self._orig_model
        vs.SentenceTransformer = self._orig_cls

    def test_importing_app_main_does_not_load_embedding_model_or_torch(self):
        code = (
            "import sys; "
            "import app.main; "
            "import app.vector_store as vs; "
            "assert vs._EMBEDDING_MODEL is None, 'model loaded on import'; "
            "assert 'torch' not in sys.modules, 'torch loaded on import'; "
            "assert 'sentence_transformers' not in sys.modules, 'sentence_transformers loaded on import'; "
            "print('LAZY_IMPORT_OK')"
        )
        env = os.environ.copy()
        env.setdefault("DB_PASSWORD", "dummy-local-pw")
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        self.assertIn("LAZY_IMPORT_OK", proc.stdout)

    def test_first_embedding_request_loads_once_and_reuses_model(self):
        import app.vector_store as vs

        fake_instance = MagicMock()
        fake_instance.encode.return_value = np.ones((1, 384), dtype="float32")
        fake_cls = MagicMock(return_value=fake_instance)

        with patch.object(vs, "SentenceTransformer", fake_cls):
            out1 = vs.get_embeddings(["return policy"])
            out2 = vs.get_embeddings(["shipping policy"])

        self.assertEqual(fake_cls.call_count, 1)
        fake_cls.assert_called_once_with(vs.MODEL_NAME, local_files_only=True)
        self.assertEqual(fake_instance.encode.call_count, 2)
        self.assertEqual(out1.shape, (1, 384))
        self.assertEqual(out2.shape, (1, 384))

    def test_concurrent_loads_instantiate_model_only_once(self):
        import app.vector_store as vs

        call_counter = {"count": 0}
        counter_lock = threading.Lock()
        barrier = threading.Barrier(6)

        def slow_ctor(*args, **kwargs):
            time.sleep(0.05)
            with counter_lock:
                call_counter["count"] += 1
            return MagicMock(name="FakeSentenceTransformer")

        results = []

        def worker():
            barrier.wait()
            results.append(vs._load_embedding_model())

        with patch.object(vs, "SentenceTransformer", side_effect=slow_ctor):
            threads = [threading.Thread(target=worker) for _ in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)

        self.assertEqual(call_counter["count"], 1)
        self.assertEqual(len(results), 6)
        self.assertTrue(all(item is results[0] for item in results))

    def test_hf_cache_resolution_local_vercel_and_explicit_override(self):
        import app.vector_store as vs

        with patch.dict(os.environ, {"HF_HOME": "", "VERCEL": "", "VERCEL_ENV": "", "VERCEL_URL": ""}):
            local_dir = vs.resolve_hf_cache_dir()
            self.assertEqual(local_dir, Path.home() / ".cache" / "huggingface")
            configured = vs._configure_hf_cache()
            self.assertEqual(configured, local_dir)
            self.assertEqual(os.environ.get("HF_HOME", ""), "")

        with patch.dict(os.environ, {"HF_HOME": "", "VERCEL": "1", "VERCEL_ENV": "production"}):
            vercel_dir = vs.resolve_hf_cache_dir()
            self.assertEqual(vercel_dir, Path("/tmp/huggingface"))

        with tempfile.TemporaryDirectory() as tmpdir:
            custom = Path(tmpdir) / "hf_custom"
            with patch.dict(os.environ, {"HF_HOME": str(custom), "VERCEL": "1"}):
                resolved = vs._configure_hf_cache()
                self.assertEqual(resolved, custom)
                self.assertEqual(os.environ["HF_HOME"], str(custom))
                self.assertTrue(custom.is_dir())

    def test_offline_missing_cache_raises_clear_error_without_poisoning_singleton(self):
        import app.vector_store as vs

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"HF_HOME": tmpdir, "HF_HUB_OFFLINE": "1"}):
                with patch.object(vs, "SentenceTransformer", side_effect=OSError("not cached")):
                    with self.assertRaises(RuntimeError) as ctx:
                        vs._load_embedding_model()

        self.assertIn(vs.MODEL_NAME, str(ctx.exception))
        self.assertIn("offline mode", str(ctx.exception).lower())
        self.assertIsNone(vs._EMBEDDING_MODEL)

    def test_remote_fallback_when_local_cache_miss_and_online(self):
        import app.vector_store as vs

        fake_instance = MagicMock()
        fake_cls = MagicMock(side_effect=[OSError("missing locally"), fake_instance])

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.dict(os.environ, {"HF_HOME": tmpdir, "HF_HUB_OFFLINE": "", "TRANSFORMERS_OFFLINE": ""}):
                with patch.object(vs, "SentenceTransformer", fake_cls):
                    loaded = vs._load_embedding_model()

        self.assertIs(loaded, fake_instance)
        self.assertEqual(fake_cls.call_count, 2)
        fake_cls.assert_any_call(vs.MODEL_NAME, local_files_only=True)
        fake_cls.assert_any_call(vs.MODEL_NAME)

    def test_existing_rag_search_and_dimensions_compatible(self):
        import app.vector_store as vs

        emb = vs.get_embeddings(["What is the return policy?"])
        self.assertEqual(emb.shape, (1, 384))
        results = vs.search_documents("What is the return policy?", top_k=2)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["filename"], "return_policy.txt")


if __name__ == "__main__":
    unittest.main()

