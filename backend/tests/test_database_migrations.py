import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from sqlalchemy import create_engine

from schema_migrations import assert_schema_current


BACKEND_DIR = Path(__file__).resolve().parents[1]


class DatabaseMigrationTests(unittest.TestCase):
    def migrate(self, database_path: Path) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment["VOXORA_DATABASE_URL"] = f"sqlite:///{database_path.as_posix()}"
        return subprocess.run(
            [sys.executable, "-B", "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=BACKEND_DIR,
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_fresh_sqlite_database_migrates_to_current_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fresh.sqlite"
            result = self.migrate(path)

            self.assertEqual(result.returncode, 0, result.stderr)
            rerun = self.migrate(path)
            self.assertEqual(rerun.returncode, 0, rerun.stderr)
            connection = sqlite3.connect(path)
            try:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    )
                }
                self.assertIn("employees", tables)
                self.assertIn("workflow_events", tables)
                self.assertIn("workflow_event_claims", tables)
                self.assertIn("call_recovery_jobs", tables)
                self.assertIn("lead_call_authorizations", tables)
                self.assertIn("lead_call_jobs", tables)
                self.assertEqual(
                    connection.execute("SELECT version_num FROM alembic_version").fetchone()[0],
                    "20261206_0002",
                )
                policy_columns = {row[1] for row in connection.execute("PRAGMA table_info(call_recovery_policies)")}
                self.assertIn("lead_outbound_enabled", policy_columns)
                lead_indexes = {
                    row[1]: row for row in connection.execute("PRAGMA index_list(leads)")
                }
                self.assertIn("uq_leads_tenant_employee_conversation", lead_indexes)
                self.assertEqual(lead_indexes["uq_leads_tenant_employee_conversation"][2], 1)
            finally:
                connection.close()

            engine = create_engine(f"sqlite:///{path.as_posix()}")
            try:
                assert_schema_current(engine)
            finally:
                engine.dispose()

    def test_legacy_sqlite_schema_is_upgraded_without_losing_lead_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "legacy.sqlite"
            connection = sqlite3.connect(path)
            try:
                connection.executescript(
                    """
                    CREATE TABLE employees (
                      id INTEGER PRIMARY KEY, name VARCHAR(80) NOT NULL,
                      role VARCHAR(100) NOT NULL, instructions TEXT NOT NULL,
                      language VARCHAR(35) NOT NULL, code_mixing BOOLEAN NOT NULL,
                      voice VARCHAR(80) NOT NULL, created_at TIMESTAMP NOT NULL,
                      updated_at TIMESTAMP NOT NULL
                    );
                    CREATE TABLE leads (
                      id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL,
                      conversation_id VARCHAR(100) NOT NULL,
                      customer_name VARCHAR(100), phone VARCHAR(20),
                      property_type VARCHAR(50), location VARCHAR(150), bhk INTEGER,
                      budget VARCHAR(100), timeline VARCHAR(100), requirements TEXT,
                      status VARCHAR(30) NOT NULL, created_at TIMESTAMP NOT NULL
                    );
                    CREATE TABLE call_recovery_policies (
                      tenant_id VARCHAR(80) PRIMARY KEY, enabled BOOLEAN NOT NULL,
                      timezone VARCHAR(80) NOT NULL, weekdays VARCHAR(32) NOT NULL,
                      start_local VARCHAR(5) NOT NULL, end_local VARCHAR(5) NOT NULL,
                      sip_trunk_id VARCHAR(180), outbound_caller_id VARCHAR(30),
                      updated_at TIMESTAMP NOT NULL
                    );
                    INSERT INTO employees VALUES
                      (7, 'Legacy employee', 'Support', 'Keep existing data',
                       'en-IN', 0, 'Voice', '2025-01-01', '2025-01-02');
                    INSERT INTO leads VALUES
                      (9, 7, 'legacy-conversation', 'Legacy lead', '+14155550124',
                       NULL, NULL, NULL, NULL, NULL, NULL, 'new', '2025-01-02');
                    INSERT INTO call_recovery_policies VALUES
                      ('default', 1, 'UTC', '0,1,2,3,4', '09:00', '17:00',
                       NULL, NULL, '2025-01-02');
                    """
                )
            finally:
                connection.close()

            result = self.migrate(path)
            self.assertEqual(result.returncode, 0, result.stderr)

            connection = sqlite3.connect(path)
            try:
                employee = connection.execute(
                    "SELECT name, is_active, tenant_id FROM employees WHERE id=7"
                ).fetchone()
                lead = connection.execute(
                    "SELECT customer_name, phone, priority, tenant_id, updated_at "
                    "FROM leads WHERE id=9"
                ).fetchone()
                policy_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(call_recovery_policies)")
                }
                policy_flags = connection.execute(
                    "SELECT enabled, lead_outbound_enabled FROM call_recovery_policies WHERE tenant_id='default'"
                ).fetchone()
                lead_indexes = {
                    row[1]: row for row in connection.execute("PRAGMA index_list(leads)")
                }
            finally:
                connection.close()

            self.assertEqual(employee, ("Legacy employee", 1, "default"))
            self.assertEqual(lead[:4], ("Legacy lead", "+14155550124", "normal", "default"))
            self.assertEqual(lead[4], "2025-01-02")
            self.assertTrue(
                {"lead_outbound_enabled", "sms_sender_number", "business_name", "alert_email", "booking_url"}
                .issubset(policy_columns)
            )
            self.assertEqual(policy_flags, (1, 0))
            self.assertIn("uq_leads_tenant_employee_conversation", lead_indexes)
            self.assertEqual(lead_indexes["uq_leads_tenant_employee_conversation"][2], 1)

    def test_lead_submission_migration_refuses_existing_duplicate_rows_without_deleting(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate-leads.sqlite"
            connection = sqlite3.connect(path)
            try:
                connection.executescript(
                    """
                    CREATE TABLE employees (
                      id INTEGER PRIMARY KEY, name VARCHAR(80) NOT NULL,
                      role VARCHAR(100) NOT NULL, instructions TEXT NOT NULL,
                      language VARCHAR(35) NOT NULL, code_mixing BOOLEAN NOT NULL,
                      voice VARCHAR(80) NOT NULL, created_at TIMESTAMP NOT NULL,
                      updated_at TIMESTAMP NOT NULL
                    );
                    CREATE TABLE leads (
                      id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL,
                      conversation_id VARCHAR(100) NOT NULL,
                      customer_name VARCHAR(100), phone VARCHAR(20),
                      property_type VARCHAR(50), location VARCHAR(150), bhk INTEGER,
                      budget VARCHAR(100), timeline VARCHAR(100), requirements TEXT,
                      status VARCHAR(30) NOT NULL, created_at TIMESTAMP NOT NULL
                    );
                    INSERT INTO employees VALUES
                      (7, 'Legacy employee', 'Support', 'Keep existing data',
                       'en-IN', 0, 'Voice', '2025-01-01', '2025-01-02');
                    INSERT INTO leads VALUES
                      (9, 7, 'same-form', 'Legacy lead A', '+14155550124',
                       NULL, NULL, NULL, NULL, NULL, NULL, 'new', '2025-01-02'),
                      (10, 7, 'same-form', 'Legacy lead B', '+14155550125',
                       NULL, NULL, NULL, NULL, NULL, NULL, 'new', '2025-01-02');
                    """
                )
            finally:
                connection.close()

            result = self.migrate(path)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("duplicate tenant/employee/conversation", result.stderr)
            connection = sqlite3.connect(path)
            try:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM leads").fetchone()[0], 2)
            finally:
                connection.close()

    def test_production_schema_check_rejects_unmigrated_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unmigrated.sqlite"
            engine = create_engine(f"sqlite:///{path.as_posix()}")
            try:
                with self.assertRaisesRegex(RuntimeError, "run alembic upgrade head"):
                    assert_schema_current(engine)
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
