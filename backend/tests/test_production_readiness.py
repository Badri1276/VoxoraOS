import json
import os
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from sqlalchemy.exc import OperationalError, SQLAlchemyError

import lead_service
import main


class ProductionReadinessEndpointTests(unittest.TestCase):
    def test_liveness_does_not_depend_on_database(self):
        with patch.object(main.engine, "connect", side_effect=AssertionError("database should not be checked")):
            self.assertEqual(main.health_live(), {"status": "ok"})

    def test_readiness_returns_ready_when_database_query_succeeds(self):
        connection = MagicMock()
        connection.__enter__.return_value = connection
        with patch.object(main.engine, "connect", return_value=connection):
            self.assertEqual(main.health_ready(), {"status": "ready"})
        connection.execute.assert_called_once()

    def test_readiness_returns_sanitized_503_when_database_is_unavailable(self):
        failure = OperationalError("SELECT 1", {}, RuntimeError("private database detail"))
        with patch.object(main.engine, "connect", side_effect=failure):
            response = main.health_ready()

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            json.loads(response.body),
            {"status": "not_ready", "dependency": "database"},
        )
        self.assertNotIn("private database detail", response.body.decode())

    def test_production_startup_rejects_sqlite_database(self):
        environment = os.environ.copy()
        environment.update(
            {
                "VOXORA_ENVIRONMENT": "production",
                "VOXORA_FRONTEND_ORIGINS": "https://app.example.invalid",
                "VOXORA_TRUSTED_HOSTS": "api.example.invalid",
                "VOXORA_DATABASE_URL": "sqlite:///:memory:",
            }
        )
        result = subprocess.run(
            [sys.executable, "-B", "-c", "import main"],
            capture_output=True,
            text=True,
            env=environment,
            check=False,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Production requires VOXORA_DATABASE_URL", result.stderr)
        self.assertIn("PostgreSQL via psycopg", result.stderr)

    def test_database_error_logging_omits_customer_details(self):
        database = MagicMock()
        database.scalar.side_effect = SQLAlchemyError("private customer phone")

        with self.assertLogs(lead_service.logger.name, level="WARNING") as captured:
            result = lead_service.save_or_update_lead(
                database,
                SimpleNamespace(id=1),
                "private-conversation-id",
                lead_service.ExtractedLead(customer_name="Private Customer"),
            )

        self.assertIsNone(result)
        self.assertIn("error_type=SQLAlchemyError", captured.output[0])
        self.assertNotIn("private", "\n".join(captured.output))


if __name__ == "__main__":
    unittest.main()
