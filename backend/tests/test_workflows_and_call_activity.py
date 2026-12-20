import asyncio
import hashlib
import hmac
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text, inspect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

import call_routes
import call_recovery
import call_service
import database
import main
import workflow_routes
import workflow_service
from models import Base, CallRecord, Employee, Lead, WorkflowEvent, WorkflowEventClaim, WorkflowSetting, CallRecoveryConsent, CallRecoveryJob, CallRecoveryPolicy
from call_recovery import schedule_missed_call_recovery
from lead_service import ExtractedLead


class WorkflowAndCallActivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=cls.engine)
        cls.Session = sessionmaker(bind=cls.engine, autoflush=False)

        def override_get_db():
            session = cls.Session()
            try:
                yield session
            finally:
                session.close()

        main.app.dependency_overrides[database.get_db] = override_get_db

    @classmethod
    def tearDownClass(cls):
        main.app.dependency_overrides.clear()
        cls.engine.dispose()

    def setUp(self):
        with self.Session() as db:
            for model in (CallRecoveryJob, CallRecoveryConsent, CallRecoveryPolicy, WorkflowEventClaim, WorkflowEvent, WorkflowSetting, CallRecord, Lead, Employee):
                db.execute(delete(model))
            db.add(Employee(name="Asha", role="Sales", instructions="Use confirmed facts.", language="en-IN", code_mixing=False, voice="Nalini"))
            db.commit()
            self.employee_id = db.scalar(select(Employee.id))
        self.client = TestClient(main.app)

    def test_webhook_outbox_deduplicates_and_waits_for_configuration(self):
        with self.Session() as db:
            event_id = workflow_service.queue_workflow_event(db, event_key="lead-created:4", event_type="lead.created", data={"lead_id": 4})
            duplicate_id = workflow_service.queue_workflow_event(db, event_key="lead-created:4", event_type="lead.created", data={"lead_id": 4})
            db.commit()
            self.assertEqual(event_id, duplicate_id)
            self.assertEqual(db.query(WorkflowEvent).count(), 1)
        with patch.object(workflow_service, "SessionLocal", self.Session), patch.object(workflow_service.os, "getenv", return_value=""):
            asyncio.run(workflow_service.dispatch_workflow_event(event_id))
        with self.Session() as db:
            event = db.get(WorkflowEvent, event_id)
            self.assertEqual(event.status, "waiting_configuration")
            self.assertEqual(event.attempts, 0)

    def test_missed_call_claim_is_tenant_scoped_durable_and_expires_after_24_hours(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = os.path.join(directory, "claims.sqlite")
            engine = create_engine(
                f"sqlite:///{database_path}",
                connect_args={"check_same_thread": False, "timeout": 10},
                poolclass=NullPool,
            )
            Base.metadata.create_all(bind=engine)
            factory = sessionmaker(bind=engine, autoflush=False)
            claimed_at = datetime(2026, 12, 3, 10, 0, tzinfo=timezone.utc)

            with factory() as db, patch.object(workflow_service, "utc_now", return_value=claimed_at):
                self.assertTrue(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-a", event_key="missed:event-1"
                ))
            with factory() as db, patch.object(workflow_service, "utc_now", return_value=claimed_at + timedelta(hours=23)):
                self.assertFalse(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-a", event_key="missed:event-1"
                ))
                self.assertTrue(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-b", event_key="missed:event-1"
                ))
                self.assertTrue(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-a", event_key="missed:event-2"
                ))

            # A new engine/session factory simulates a process restart against the same DB file.
            engine.dispose()
            restarted_engine = create_engine(
                f"sqlite:///{database_path}",
                connect_args={"check_same_thread": False, "timeout": 10},
                poolclass=NullPool,
            )
            restarted_factory = sessionmaker(bind=restarted_engine, autoflush=False)
            with restarted_factory() as db, patch.object(workflow_service, "utc_now", return_value=claimed_at + timedelta(hours=23)):
                self.assertFalse(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-a", event_key="missed:event-1"
                ))
            with restarted_factory() as db, patch.object(workflow_service, "utc_now", return_value=claimed_at + timedelta(hours=24)):
                self.assertTrue(workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-a", event_key="missed:event-1"
                ))
            restarted_engine.dispose()

    def test_concurrent_missed_call_claims_have_exactly_one_winner(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = os.path.join(directory, "concurrent-claims.sqlite")
            engine = create_engine(
                f"sqlite:///{database_path}",
                connect_args={"check_same_thread": False, "timeout": 10},
                poolclass=NullPool,
            )
            Base.metadata.create_all(bind=engine)
            factory = sessionmaker(bind=engine, autoflush=False)
            workers = 8
            start = threading.Barrier(workers)

            def claim_once():
                with factory() as db:
                    start.wait(timeout=5)
                    return workflow_service.claim_missed_call_event(
                        db, tenant_id="tenant-concurrent", event_key="missed:one-event"
                    )

            with ThreadPoolExecutor(max_workers=workers) as pool:
                results = list(pool.map(lambda _index: claim_once(), range(workers)))
            self.assertEqual(results.count(True), 1)
            self.assertEqual(results.count(False), workers - 1)
            with factory() as db:
                self.assertEqual(db.query(WorkflowEventClaim).count(), 1)
            engine.dispose()

    def test_missed_call_claim_database_failure_raises_without_claiming(self):
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(bind=engine)
        WorkflowEventClaim.__table__.drop(bind=engine)
        factory = sessionmaker(bind=engine, autoflush=False)
        with factory() as db:
            with self.assertRaises(SQLAlchemyError):
                workflow_service.claim_missed_call_event(
                    db, tenant_id="tenant-db-error", event_key="missed:db-error"
                )
        engine.dispose()

    def test_webhook_delivery_signs_payload_and_uses_idempotency_key(self):
        with self.Session() as db:
            event_id = workflow_service.queue_workflow_event(db, event_key="call:room-1:call.completed", event_type="call.completed", data={"call_id": "room-1"})
            db.commit()
        class Response:
            status_code = 202
        class Client:
            async def __aenter__(self): return self
            async def __aexit__(self, *_args): return None
            async def post(self, url, **kwargs):
                self.kwargs = kwargs
                return Response()
        fake_client = Client()
        def getenv(key, default=""):
            return {"N8N_WEBHOOK_URL": "http://localhost:5678/webhook/voxora", "N8N_WEBHOOK_SECRET": "test-secret"}.get(key, default)
        with patch.object(workflow_service, "SessionLocal", self.Session), patch.object(workflow_service.os, "getenv", side_effect=getenv), patch.object(workflow_service.httpx, "AsyncClient", return_value=fake_client):
            asyncio.run(workflow_service.dispatch_workflow_event(event_id))
        with self.Session() as db:
            event = db.get(WorkflowEvent, event_id)
            self.assertEqual(event.status, "delivered")
            self.assertEqual(event.response_code, 202)
            self.assertEqual(event.attempts, 1)
            signature = hmac.new(b"test-secret", event.payload.encode(), hashlib.sha256).hexdigest()
            self.assertEqual(fake_client.kwargs["headers"]["X-Voxora-Signature"], f"sha256={signature}")
            self.assertEqual(fake_client.kwargs["headers"]["Idempotency-Key"], event.event_key)

    def test_webhook_failure_is_bounded_and_does_not_log_payload(self):
        with self.Session() as db:
            event_id = workflow_service.queue_workflow_event(db, event_key="call:room-failed:call.completed", event_type="call.completed", data={"customer_name": "Private Name"})
            db.commit()
        class Client:
            async def __aenter__(self): return self
            async def __aexit__(self, *_args): return None
            async def post(self, *_args, **_kwargs): raise workflow_service.httpx.ConnectError("private endpoint details")
        def getenv(key, default=""):
            return {"N8N_WEBHOOK_URL": "http://localhost:5678/webhook/voxora", "N8N_WEBHOOK_SECRET": "test-secret"}.get(key, default)
        with patch.object(workflow_service, "SessionLocal", self.Session), patch.object(workflow_service.os, "getenv", side_effect=getenv), patch.object(workflow_service.httpx, "AsyncClient", return_value=Client()), patch.object(workflow_service.asyncio, "sleep", new=AsyncMock()):
            asyncio.run(workflow_service.dispatch_workflow_event(event_id))
        with self.Session() as db:
            event = db.get(WorkflowEvent, event_id)
            self.assertEqual(event.status, "failed")
            self.assertEqual(event.attempts, 3)
            self.assertNotIn("Private Name", event.last_error or "")
            self.assertNotIn("private endpoint details", event.last_error or "")

    def test_workflow_execution_history_is_tenant_scoped(self):
        with self.Session() as db:
            queue_a = workflow_service.queue_workflow_event(db, event_key="lead:1", event_type="lead.created", data={"tenant_id": "tenant-a", "lead_id": 1})
            queue_b = workflow_service.queue_workflow_event(db, event_key="lead:1", event_type="lead.created", data={"tenant_id": "tenant-b", "lead_id": 1})
            db.commit()
            self.assertNotEqual(queue_a, queue_b)
        credentials = json.dumps({
            "tenant-a": "a-secret-key-for-tests-at-least-32-bytes",
            "tenant-b": "b-secret-key-for-tests-at-least-32-bytes",
        })
        with patch.dict(os.environ, {"VOXORA_TENANT_KEYS": credentials}):
            response = self.client.get("/api/workflows/executions", headers={"X-Voxora-Tenant-Id": "tenant-a", "X-Voxora-Tenant-Key": "a-secret-key-for-tests-at-least-32-bytes"})
            denied = self.client.get("/api/workflows/executions", headers={"X-Voxora-Tenant-Id": "tenant-b", "X-Voxora-Tenant-Key": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["tenant_id"] for item in response.json()["executions"]], ["tenant-a"])
        self.assertEqual(denied.status_code, 401)

    def test_workflow_settings_can_disable_and_reenable_event_type(self):
        response = self.client.patch("/api/workflows/new-lead-follow-up", json={"enabled": False})
        self.assertEqual(response.status_code, 200)
        with self.Session() as db:
            event_id = workflow_service.queue_workflow_event(db, event_key="lead-created:disabled", event_type="lead.created", data={"lead_id": 2})
            db.commit()
            self.assertEqual(db.get(WorkflowEvent, event_id).status, "disabled")
        self.assertEqual(self.client.patch("/api/workflows/new-lead-follow-up", json={"enabled": True}).status_code, 200)

    def test_lead_create_update_and_search_persist_with_qualification_event(self):
        created = self.client.post("/api/leads", json={"employee_id": self.employee_id, "customer_name": "Ravi", "phone": "5551234", "email": "ravi@example.com", "location": "North District", "budget": "90L", "priority": "high"})
        self.assertEqual(created.status_code, 201, created.text)
        lead_id = created.json()["id"]
        self.assertEqual(self.client.get("/api/leads?search=North").json()["leads"][0]["id"], lead_id)
        updated = self.client.patch(f"/api/leads/{lead_id}", json={"status": "qualified", "follow_up_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(), "notes": "Customer requested a follow-up."})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["status"], "qualified")
        with self.Session() as db:
            self.assertEqual(db.query(WorkflowEvent).filter(WorkflowEvent.event_type == "lead.qualified").count(), 1)
            self.assertEqual(db.query(WorkflowEvent).filter(WorkflowEvent.event_type == "follow_up.scheduled").count(), 1)
            event = db.query(WorkflowEvent).filter(WorkflowEvent.event_type == "lead.qualified").one()
            self.assertEqual(json.loads(event.payload)["data"]["email"], "ravi@example.com")

    def test_lead_form_replay_is_idempotent_and_rejects_changed_payload(self):
        form = {
            "employee_id": self.employee_id,
            "conversation_id": "lead-form-550e8400-e29b-41d4-a716-446655440000",
            "customer_name": "Form Lead",
            "phone": "+14155550124",
            "email": "form@example.com",
            "requirements": "Interested in a consultation.",
        }
        first = self.client.post("/api/leads", json=form)
        replay = self.client.post("/api/leads", json=form)
        changed = self.client.post("/api/leads", json={**form, "phone": "+14155550125"})
        separate = self.client.post("/api/leads", json={
            **form,
            "conversation_id": "lead-form-" + str(uuid4()),
            "customer_name": "Separate Form Lead",
        })
        self.assertEqual(first.status_code, 201, first.text)
        self.assertEqual(replay.status_code, 201, replay.text)
        self.assertEqual(replay.json()["id"], first.json()["id"])
        self.assertEqual(changed.status_code, 409, changed.text)
        self.assertIn("different form data", changed.json()["detail"])
        self.assertEqual(separate.status_code, 201, separate.text)
        self.assertNotEqual(separate.json()["id"], first.json()["id"])
        with self.Session() as db:
            leads = db.query(Lead).filter(Lead.conversation_id == form["conversation_id"]).all()
            events = db.query(WorkflowEvent).filter(WorkflowEvent.event_key == f"default:lead-created:{first.json()['id']}").all()
        self.assertEqual(len(leads), 1)
        self.assertEqual(len(events), 1)

    def test_lead_form_rejects_invalid_submission_uuid_before_persisting(self):
        conversation_id = "lead-form-not-a-uuid"
        response = self.client.post("/api/leads", json={
            "employee_id": self.employee_id,
            "conversation_id": conversation_id,
            "customer_name": "Invalid Submission ID",
            "phone": "+14155550124",
        })
        self.assertEqual(response.status_code, 422, response.text)
        with self.Session() as db:
            self.assertEqual(db.query(Lead).filter(Lead.conversation_id == conversation_id).count(), 0)

    def test_livekit_call_start_finish_detail_and_event_persistence(self):
        started_at = datetime.now(timezone.utc).isoformat()
        started = self.client.post("/api/calls/start", json={"call_id": "voxora-call-test-1", "employee_id": self.employee_id, "started_at": started_at})
        self.assertEqual(started.status_code, 201, started.text)
        enriched_start = self.client.post("/api/calls/start", json={"call_id": "voxora-call-test-1", "employee_id": self.employee_id, "customer_phone": "+14155550124", "customer_name": "Ravi"})
        self.assertTrue(enriched_start.json()["duplicate"])
        self.assertEqual(self.client.get("/api/calls/voxora-call-test-1").json()["customer_phone"], "+14155550124")
        turns = [
            {"role": "user", "content": "Please book an appointment to see a 2 bedroom home in North District."},
            {"role": "assistant", "content": "I can record your appointment request, but the team has not been notified yet."},
        ]
        with patch.object(call_routes, "finalize_call_record"):
            finished = self.client.post("/api/calls/voxora-call-test-1/finish", json={"employee_id": self.employee_id, "status": "completed", "transcript": turns})
            duplicate_finish = self.client.post("/api/calls/voxora-call-test-1/finish", json={"employee_id": self.employee_id, "status": "completed", "transcript": turns})
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertTrue(duplicate_finish.json()["duplicate"])
        detail = self.client.get("/api/calls/voxora-call-test-1")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["employee_name"], "Asha")
        self.assertIn("appointment request", detail.json()["summary"])
        self.assertEqual(len(json.loads(detail.json()["transcript"])), 2)
        self.assertEqual(self.client.get("/api/calls?employee_id=" + str(self.employee_id)).json()["calls"][0]["call_id"], "voxora-call-test-1")
        with self.Session() as db:
            self.assertEqual(db.query(WorkflowEvent).filter(WorkflowEvent.event_type == "appointment.requested").count(), 1)

    def test_livekit_token_dispatch_metadata_uses_authenticated_tenant(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        tenant_id = "tenant-livekit-token-test"
        tenant_key = "unit-test-key-for-tenant-auth-tests-at-least-32-bytes"
        with self.Session() as db:
            employee = Employee(
                tenant_id=tenant_id,
                name="Tenant Voice Employee",
                role="Assistant",
                instructions="Use confirmed facts.",
                language="en-US",
                code_mixing=False,
                voice="TestVoice",
            )
            db.add(employee)
            db.commit()
            employee_id = employee.id

        token_builder = MagicMock()
        token_builder.with_identity.return_value = token_builder
        token_builder.with_ttl.return_value = token_builder
        token_builder.with_grants.return_value = token_builder
        token_builder.with_room_config.return_value = token_builder
        token_builder.to_jwt.return_value = "test-livekit-token"
        dispatch_factory = MagicMock(
            side_effect=lambda **kwargs: SimpleNamespace(**kwargs)
        )
        room_config_factory = MagicMock(
            side_effect=lambda **kwargs: SimpleNamespace(**kwargs)
        )

        with (
            patch.object(main, "LIVEKIT_URL", "wss://livekit.example.invalid"),
            patch.object(main, "LIVEKIT_API_KEY", "test-api-key"),
            patch.object(main, "LIVEKIT_API_SECRET", "test-api-secret"),
            patch("livekit.api.AccessToken", return_value=token_builder),
            patch("livekit.api.VideoGrants"),
            patch("livekit.api.RoomAgentDispatch", dispatch_factory),
            patch("livekit.api.RoomConfiguration", room_config_factory),
            patch.dict(
                os.environ,
                {"VOXORA_TENANT_KEYS": json.dumps({tenant_id: tenant_key})},
            ),
        ):
            response = self.client.post(
                "/api/livekit/token",
                json={"employee_id": employee_id},
                headers={
                    "X-Voxora-Tenant-Id": tenant_id,
                    "X-Voxora-Tenant-Key": tenant_key,
                },
            )

        self.assertEqual(response.status_code, 200, response.text)
        room_config = token_builder.with_room_config.call_args.args[0]
        dispatch = room_config.agents[0]
        metadata = json.loads(dispatch.metadata)
        self.assertEqual(metadata["employee_id"], employee_id)
        self.assertEqual(metadata["tenant_id"], tenant_id)

    def test_post_call_analysis_stores_summary_without_creating_empty_lead(self):
        messages = [{"role": "user", "content": "I am browsing options."}, {"role": "assistant", "content": "I can help compare options."}]
        analysis = ExtractedLead(conversation_summary="Caller is browsing options and asked for help comparing them.")
        started = datetime.now(timezone.utc) - timedelta(seconds=15)
        with patch.object(call_service, "SessionLocal", self.Session), patch.object(call_service, "extract_lead_from_conversation", return_value=analysis), patch.dict(os.environ, {"SARVAM_API_KEY": "test-sentinel"}):
            call_service.finalize_call_record(call_id="call-summary-test", employee_id=self.employee_id, started_at=started, status="completed", messages=messages)
        with self.Session() as db:
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == "call-summary-test"))
            self.assertEqual(call.summary, analysis.conversation_summary)
            self.assertEqual(db.query(Lead).count(), 0)

    def test_background_call_events_keep_employee_tenant_scope(self):
        with self.Session() as db:
            employee = Employee(
                tenant_id="tenant-b",
                name="Tenant B agent",
                role="Sales",
                instructions="Use confirmed facts.",
                language="en-IN",
                code_mixing=False,
                voice="Nalini",
            )
            db.add(employee)
            db.commit()
            employee_id = employee.id
            db.add(CallRecord(
                tenant_id="tenant-b", call_id="tenant-b-callback-call",
                employee_id=employee_id, customer_phone="+14155550124",
                started_at=datetime.now(timezone.utc) - timedelta(seconds=10),
            ))
            db.commit()

        with patch.object(call_service, "SessionLocal", self.Session), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            call_service.finalize_call_record(
                call_id="tenant-b-callback-call",
                employee_id=employee_id,
                started_at=datetime.now(timezone.utc) - timedelta(seconds=10),
                status="missed",
                messages=[{"role": "user", "content": "Please call me back."}],
            )

        with self.Session() as db:
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == "tenant-b-callback-call"))
            events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.event_key.like("tenant-b:%"))).all()
            self.assertEqual(call.tenant_id, "tenant-b")
            self.assertEqual({event.event_type for event in events}, {"call.missed", "callback.requested"})
            self.assertTrue(all(event.tenant_id == "tenant-b" for event in events))
            self.assertTrue(all(json.loads(event.payload)["tenant_id"] == "tenant-b" for event in events))

    def test_missed_and_callback_events_include_tenant_scoped_lead_details_and_dedupe(self):
        with self.Session() as db:
            employee = db.get(Employee, self.employee_id)
            employee.tenant_id = "tenant-payload"
            lead = Lead(
                tenant_id="tenant-payload", employee_id=self.employee_id,
                conversation_id="payload-call", customer_name="Mira Shah",
                phone="+919876543210", email="mira@example.com", intent="buy",
                requirements="Two bedroom home", property_type="apartment",
                location="North District", budget="90L", timeline="soon",
            )
            db.add(lead)
            db.flush()
            lead_id = lead.id
            db.add(CallRecord(
                tenant_id="tenant-payload", call_id="payload-call",
                employee_id=self.employee_id, lead_id=lead_id,
                started_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                customer_name="Mira Shah", customer_phone="+919876543210",
            ))
            db.commit()

        args = dict(
            call_id="payload-call", employee_id=self.employee_id,
            started_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="missed", messages=[{"role": "user", "content": "Please call me back."}],
        )
        with patch.object(call_service, "SessionLocal", self.Session), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            call_service.finalize_call_record(**args)
            call_service.finalize_call_record(**args)

        with self.Session() as db:
            events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.tenant_id == "tenant-payload")).all()
            by_type = {event.event_type: event for event in events}
            self.assertEqual(set(by_type), {"call.missed", "callback.requested"})
            self.assertEqual(len(events), 2)
            for event_type in ("call.missed", "callback.requested"):
                envelope = json.loads(by_type[event_type].payload)
                data = envelope["data"]
                self.assertEqual(envelope["tenant_id"], "tenant-payload")
                self.assertEqual(data["lead_id"], lead_id)
                self.assertEqual(data["customer_name"], "Mira Shah")
                self.assertEqual(data["phone"], "+919876543210")
                self.assertEqual(data["email"], "mira@example.com")
                self.assertEqual(data["intent"], "buy")
                self.assertEqual(data["requirements"], "Two bedroom home")
            self.assertEqual(by_type["call.missed"].event_key, "tenant-payload:call:payload-call:call.missed")
            self.assertEqual(by_type["callback.requested"].event_key, "tenant-payload:call:payload-call:callback")

    def test_missed_call_without_e164_phone_creates_no_event_or_callback(self):
        with patch.object(call_service, "SessionLocal", self.Session), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            call_service.finalize_call_record(
                call_id="partial-contact-call", employee_id=self.employee_id,
                started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                status="missed", messages=[{"role": "user", "content": "Call me back please."}],
            )
        with self.Session() as db:
            events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.event_key.like("default:call:partial-contact-call:%"))).all()
            self.assertEqual(events, [])
            self.assertEqual(db.query(CallRecoveryJob).count(), 0)

    def test_call_missed_outbox_rejects_missing_and_invalid_e164_before_dedupe(self):
        invalid_phones = [None, "", "4155550124", "+0123456789", "+1234567", "+1234567890123456", 14155550124]
        with self.Session() as db:
            valid_id = workflow_service.queue_workflow_event(
                db, event_key="phone-guard:duplicate", event_type="call.missed",
                data={"tenant_id": "default", "phone": "+14155550124", "call_id": "phone-guard"},
            )
            db.flush()
            original_payload = db.get(WorkflowEvent, valid_id).payload
            for index, phone in enumerate(invalid_phones):
                result = workflow_service.queue_workflow_event(
                    db, event_key=f"phone-guard:invalid:{index}", event_type="call.missed",
                    data={"tenant_id": "default", "phone": phone, "call_id": "phone-guard"},
                )
                self.assertIsNone(result)
            duplicate_result = workflow_service.queue_workflow_event(
                db, event_key="phone-guard:duplicate", event_type="call.missed",
                data={"tenant_id": "default", "phone": "not-a-number", "call_id": "phone-guard"},
            )
            self.assertIsNone(duplicate_result)
            db.flush()
            self.assertEqual(db.get(WorkflowEvent, valid_id).payload, original_payload)
            self.assertEqual(db.query(WorkflowEvent).count(), 1)

    def test_missed_callback_is_durable_idempotent_and_delayed_35_seconds(self):
        now = datetime.now(timezone.utc)
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC",
                weekdays=",".join(str(day) for day in range(7)),
                start_local="00:00", end_local="23:59",
                sip_trunk_id="configured-trunk-reference", outbound_caller_id="+14155550123",
            ))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", callback_consent=True,
                sms_consent=True, do_not_call=False, consent_source="verified opt-in record",
            ))
            db.flush()
            with patch.object(call_recovery, "ZoneInfo", return_value=timezone.utc):
                job = schedule_missed_call_recovery(
                    db, tenant_id="default", event_key="default:call:durable-test:call.missed",
                    call_id="durable-test", employee_id=self.employee_id, phone="+14155550124",
                )
            db.commit()
            scheduled_at = job.scheduled_at.replace(tzinfo=timezone.utc) if job.scheduled_at.tzinfo is None else job.scheduled_at
            delay = (scheduled_at - now).total_seconds()
            self.assertEqual(job.status, "queued")
            self.assertGreaterEqual(delay, 34)
            self.assertLessEqual(delay, 36)
            duplicate = schedule_missed_call_recovery(
                db, tenant_id="default", event_key="default:call:durable-test:call.missed",
                call_id="durable-test", employee_id=self.employee_id, phone="+14155550124",
            )
            db.commit()
            self.assertEqual(duplicate.id, job.id)
            self.assertEqual(db.query(CallRecoveryJob).count(), 1)

    def test_missed_event_carries_tenant_policy_and_consent_for_n8n(self):
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC", weekdays="0,1,2,3,4",
                start_local="09:00", end_local="17:00", business_name="Tenant Business",
                sms_sender_number="+14155550123", alert_email="ops@example.invalid",
                booking_url="https://booking.example.invalid",
            ))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", sms_consent=True,
                callback_consent=True, do_not_call=False, consent_source="test fixture",
            ))
            db.add(CallRecord(
                tenant_id="default", call_id="policy-payload", employee_id=self.employee_id,
                customer_phone="+14155550124", started_at=datetime.now(timezone.utc)-timedelta(seconds=5),
            ))
            db.commit()
        with patch.object(call_service, "SessionLocal", self.Session), \
             patch.object(call_recovery, "ZoneInfo", return_value=timezone.utc), \
             patch.dict(os.environ, {"SARVAM_API_KEY":""}):
            call_service.finalize_call_record(
                call_id="policy-payload", employee_id=self.employee_id,
                started_at=datetime.now(timezone.utc)-timedelta(seconds=5), status="missed", messages=[],
            )
        with self.Session() as db:
            event = db.scalar(select(WorkflowEvent).where(WorkflowEvent.event_type == "call.missed"))
            envelope = json.loads(event.payload)
            data = envelope["data"]
            self.assertEqual(envelope["event_type"], "call.missed")
            self.assertEqual(envelope["tenant_id"], "default")
            self.assertTrue(data["sms_consent"])
            self.assertTrue(data["callback_consent"])
            self.assertTrue(data["recovery_enabled"])
            self.assertEqual(data["business_hours"]["timezone"], "UTC")
            self.assertEqual(data["sms_sender_number"], "+14155550123")
            self.assertEqual(data["alert_email"], "ops@example.invalid")
            self.assertEqual(data["booking_url"], "https://booking.example.invalid")

    def test_both_missed_call_producers_share_complete_recovery_data_before_delivery(self):
        policy_values = {
            "enabled": True,
            "timezone": "UTC",
            "weekdays": "0,1,2,3,4",
            "start_local": "09:00",
            "end_local": "17:00",
            "business_name": "Tenant Business",
            "sms_sender_number": "+14155550123",
            "alert_email": "ops@example.invalid",
            "booking_url": "https://booking.example.invalid",
        }
        with self.Session() as db:
            db.add(CallRecoveryPolicy(tenant_id="default", **policy_values))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", sms_consent=True,
                callback_consent=False, do_not_call=False, consent_source="test fixture",
            ))
            db.add_all([
                CallRecord(
                    tenant_id="default", call_id="route-complete-contract",
                    employee_id=self.employee_id, customer_phone="+14155550124",
                    customer_name="Example Caller", started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                ),
                CallRecord(
                    tenant_id="default", call_id="service-complete-contract",
                    employee_id=self.employee_id, customer_phone="+14155550124",
                    customer_name="Example Caller", started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                ),
            ])
            db.commit()

        with patch.object(call_routes, "finalize_call_record"), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            response = self.client.post(
                "/api/calls/route-complete-contract/finish",
                json={"employee_id": self.employee_id, "status": "missed", "transcript": []},
            )
        self.assertEqual(response.status_code, 200, response.text)

        event_key = "default:call:route-complete-contract:call.missed"
        with self.Session() as db:
            route_event = db.scalar(select(WorkflowEvent).where(WorkflowEvent.event_key == event_key))
            self.assertIsNotNone(route_event)
            route_payload_before_delivery = route_event.payload
            route_data = json.loads(route_event.payload)["data"]
            self.assertTrue(route_data["sms_consent"])
            self.assertFalse(route_data["callback_consent"])
            self.assertFalse(route_data["do_not_call"])
            self.assertTrue(route_data["recovery_enabled"])
            self.assertEqual(route_data["business_hours"]["timezone"], "UTC")
            self.assertEqual(route_data["business_name"], "Tenant Business")
            self.assertEqual(route_data["sms_sender_number"], "+14155550123")
            self.assertEqual(route_data["alert_email"], "ops@example.invalid")
            self.assertEqual(route_data["booking_url"], "https://booking.example.invalid")
            route_event.status = "delivered"
            db.commit()

        with patch.object(call_service, "SessionLocal", self.Session), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            call_service.finalize_call_record(
                call_id="route-complete-contract",
                employee_id=self.employee_id,
                started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                status="missed",
                messages=[],
            )
            call_service.finalize_call_record(
                call_id="service-complete-contract",
                employee_id=self.employee_id,
                started_at=datetime.now(timezone.utc) - timedelta(seconds=5),
                status="missed",
                messages=[],
            )

        recovery_keys = (
            "sms_consent", "callback_consent", "do_not_call", "recovery_enabled",
            "business_hours", "business_name", "sms_sender_number", "alert_email", "booking_url",
        )
        with self.Session() as db:
            route_events = db.scalars(select(WorkflowEvent).where(WorkflowEvent.event_key == event_key)).all()
            service_event = db.scalar(select(WorkflowEvent).where(
                WorkflowEvent.event_key == "default:call:service-complete-contract:call.missed"
            ))
            self.assertEqual(len(route_events), 1)
            self.assertEqual(route_events[0].payload, route_payload_before_delivery)
            self.assertIsNotNone(service_event)
            route_data_after_delivery = json.loads(route_events[0].payload)["data"]
            service_data = json.loads(service_event.payload)["data"]
            self.assertEqual(
                {key: route_data_after_delivery[key] for key in recovery_keys},
                {key: service_data[key] for key in recovery_keys},
            )

    def test_missing_consent_and_policy_remain_fail_closed_in_shared_event_builder(self):
        with self.Session() as db:
            data = workflow_service.build_call_event_data(
                db,
                tenant_id="default",
                call_id="no-recovery-config",
                employee_id=self.employee_id,
                status="missed",
                phone="+14155550124",
            )
        self.assertFalse(data["sms_consent"])
        self.assertFalse(data["callback_consent"])
        self.assertFalse(data["do_not_call"])
        self.assertFalse(data["recovery_enabled"])
        self.assertIsNone(data["business_hours"])
        self.assertIsNone(data["business_name"])
        self.assertIsNone(data["sms_sender_number"])
        self.assertIsNone(data["alert_email"])
        self.assertIsNone(data["booking_url"])

    def test_enabled_policy_does_not_infer_missing_sms_consent(self):
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC", weekdays="0,1,2,3,4",
                start_local="09:00", end_local="17:00", sms_sender_number="+14155550123",
            ))
            db.flush()
            data = workflow_service.build_call_event_data(
                db,
                tenant_id="default",
                call_id="policy-without-consent",
                employee_id=self.employee_id,
                status="missed",
                phone="+14155550124",
            )
        self.assertTrue(data["recovery_enabled"])
        self.assertFalse(data["sms_consent"])
        self.assertFalse(data["callback_consent"])

    def test_recovery_fails_closed_without_consent_and_is_tenant_scoped(self):
        with self.Session() as db:
            db.add(CallRecoveryConsent(
                tenant_id="another-tenant", phone="+14155550124", callback_consent=True,
                sms_consent=True, do_not_call=False, consent_source="other tenant record",
            ))
            db.flush()
            job = schedule_missed_call_recovery(
                db, tenant_id="default", event_key="default:call:no-consent:call.missed",
                call_id="no-consent", employee_id=self.employee_id, phone="+14155550124",
            )
            db.commit()
            self.assertEqual(job.status, "blocked")
            self.assertEqual(job.reason, "callback_consent_missing")
            self.assertIsNone(job.scheduled_at)

    def test_callback_dispatch_without_livekit_configuration_never_dials(self):
        from call_recovery import _dispatch_one
        with self.Session() as db:
            job = CallRecoveryJob(
                tenant_id="default", event_key="no-livekit-config", call_id="no-livekit",
                employee_id=self.employee_id, phone="+14155550124", status="queued",
                scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
            db.add(job); db.commit(); job_id = job.id
        with patch.object(call_recovery, "SessionLocal", self.Session), patch.dict(os.environ, {"LIVEKIT_URL":"", "LIVEKIT_API_KEY":"", "LIVEKIT_API_SECRET":""}):
            asyncio.run(_dispatch_one(job_id))
        with self.Session() as db:
            job = db.get(CallRecoveryJob, job_id)
            self.assertEqual(job.status, "blocked")
            self.assertEqual(job.reason, "configuration_or_permission_changed_before_dial")
            self.assertEqual(job.attempts, 1)

    def test_callback_dispatch_uses_tenant_employee_and_configured_sip_with_mocks(self):
        from unittest.mock import MagicMock
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC", weekdays="0,1,2,3,4,5,6",
                start_local="00:00", end_local="23:59", sip_trunk_id="mock-trunk",
                outbound_caller_id="+14155550123",
            ))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", callback_consent=True,
                sms_consent=False, do_not_call=False, consent_source="test fixture",
            ))
            job = CallRecoveryJob(
                tenant_id="default", event_key="mock-dispatch", call_id="mock-call",
                employee_id=self.employee_id, phone="+14155550124", status="queued",
                scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
            db.add(job); db.commit(); job_id = job.id

        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock()
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        config = {"LIVEKIT_URL":"wss://livekit.example.invalid", "LIVEKIT_API_KEY":"test-key", "LIVEKIT_API_SECRET":"test-secret", "LIVEKIT_AGENT_NAME":"test-employee-agent"}
        with patch.object(call_recovery, "SessionLocal", self.Session), \
             patch.object(call_recovery, "ZoneInfo", return_value=timezone.utc), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk) as livekit_api, patch.dict(os.environ, config):
            asyncio.run(call_recovery._dispatch_one(job_id))

        livekit_api.assert_called_once()
        fake_lk.room.create_room.assert_awaited_once()
        fake_lk.agent_dispatch.create_dispatch.assert_awaited_once()
        sip_request = fake_lk.sip.create_sip_participant.await_args.args[0]
        self.assertEqual(sip_request.sip_trunk_id, "mock-trunk")
        self.assertEqual(sip_request.sip_call_to, "+14155550124")
        self.assertEqual(sip_request.sip_number, "+14155550123")
        self.assertFalse(sip_request.wait_until_answered)
        dispatch = fake_lk.agent_dispatch.create_dispatch.await_args.args[0]
        metadata = json.loads(dispatch.metadata)
        self.assertEqual(metadata["employee_id"], self.employee_id)
        self.assertEqual(metadata["tenant_id"], "default")
        with self.Session() as db:
            job = db.get(CallRecoveryJob, job_id)
            self.assertEqual(job.status, "dialing")
            self.assertIsNotNone(job.room_name)

    def test_ambiguous_sip_error_is_recorded_without_automatic_redial(self):
        from unittest.mock import MagicMock
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC", weekdays="0,1,2,3,4,5,6",
                start_local="00:00", end_local="23:59", sip_trunk_id="mock-trunk",
                outbound_caller_id="+14155550123",
            ))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", callback_consent=True,
                do_not_call=False, consent_source="test fixture",
            ))
            job = CallRecoveryJob(
                tenant_id="default", event_key="ambiguous-sip", call_id="ambiguous-sip",
                employee_id=self.employee_id, phone="+14155550124", status="queued",
                scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
            db.add(job); db.commit(); job_id = job.id
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock(side_effect=TimeoutError())
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        config = {"LIVEKIT_URL":"wss://livekit.example.invalid", "LIVEKIT_API_KEY":"test-key", "LIVEKIT_API_SECRET":"test-secret"}
        with patch.object(call_recovery, "SessionLocal", self.Session), \
             patch.object(call_recovery, "ZoneInfo", return_value=timezone.utc), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk), patch.dict(os.environ, config):
            asyncio.run(call_recovery._dispatch_one(job_id))
        fake_lk.sip.create_sip_participant.assert_awaited_once()
        with self.Session() as db:
            job = db.get(CallRecoveryJob, job_id)
            self.assertEqual(job.status, "outcome_unknown")
            self.assertEqual(job.reason, "livekit_dial_result_unknown")
            self.assertEqual(job.attempts, 1)

    def test_livekit_cleanup_error_after_sip_acceptance_is_not_redialed(self):
        from unittest.mock import MagicMock
        with self.Session() as db:
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=True, timezone="UTC", weekdays="0,1,2,3,4,5,6",
                start_local="00:00", end_local="23:59", sip_trunk_id="mock-trunk",
                outbound_caller_id="+14155550123",
            ))
            db.add(CallRecoveryConsent(
                tenant_id="default", phone="+14155550124", callback_consent=True,
                do_not_call=False, consent_source="test fixture",
            ))
            job = CallRecoveryJob(
                tenant_id="default", event_key="cleanup-after-sip", call_id="cleanup-after-sip",
                employee_id=self.employee_id, phone="+14155550124", status="queued",
                scheduled_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
            db.add(job); db.commit(); job_id = job.id
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock()
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(side_effect=RuntimeError("cleanup failed"))
        config = {"LIVEKIT_URL":"wss://livekit.example.invalid", "LIVEKIT_API_KEY":"test-key", "LIVEKIT_API_SECRET":"test-secret"}
        with patch.object(call_recovery, "SessionLocal", self.Session), \
             patch.object(call_recovery, "ZoneInfo", return_value=timezone.utc), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk), patch.dict(os.environ, config):
            asyncio.run(call_recovery._dispatch_one(job_id))
            asyncio.run(call_recovery._dispatch_one(job_id))
        self.assertEqual(fake_lk.sip.create_sip_participant.await_count, 1)
        with self.Session() as db:
            job = db.get(CallRecoveryJob, job_id)
            self.assertEqual(job.status, "outcome_unknown")
            self.assertEqual(job.reason, "livekit_dial_result_unknown")

    def test_appointment_event_has_contact_context_but_no_unconfirmed_slot(self):
        with self.Session() as db:
            lead = Lead(
                employee_id=self.employee_id, conversation_id="appointment-call",
                customer_name="Dev Rao", phone=None, email=None,
                intent="appointment", requirements="View a two bedroom home",
            )
            db.add(lead)
            db.flush()
            db.add(CallRecord(
                call_id="appointment-call", employee_id=self.employee_id,
                lead_id=lead.id, started_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            ))
            db.commit()
            lead_id = lead.id

        with patch.object(call_service, "SessionLocal", self.Session), patch.dict(os.environ, {"SARVAM_API_KEY": ""}):
            call_service.finalize_call_record(
                call_id="appointment-call", employee_id=self.employee_id,
                started_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                status="completed", messages=[{"role": "user", "content": "I would like to book an appointment."}],
            )
        with self.Session() as db:
            event = db.scalar(select(WorkflowEvent).where(WorkflowEvent.event_type == "appointment.requested"))
            self.assertIsNotNone(event)
            envelope = json.loads(event.payload)
            data = envelope["data"]
            self.assertEqual(data["lead_id"], lead_id)
            self.assertEqual(data["customer_name"], "Dev Rao")
            self.assertIsNone(data["phone"])
            self.assertIsNone(data["email"])
            self.assertEqual(data["requirements"], "View a two bedroom home")
            self.assertFalse({"appointment_at", "requested_at", "date", "time", "timezone"} & data.keys())
            self.assertNotIn("transcript", data)

    def test_unsigned_follow_up_callback_is_rejected_and_signed_callback_is_idempotent(self):
        with self.Session() as db:
            lead = Lead(employee_id=self.employee_id, conversation_id="followup-test", status="contacted", priority="normal", follow_up_at=datetime.now(timezone.utc) - timedelta(minutes=1))
            db.add(lead); db.commit(); lead_id = lead.id
        body = json.dumps({"event_key": f"follow-up-due:{lead_id}:test", "lead_id": lead_id}, separators=(",", ":"))
        self.assertEqual(self.client.post("/api/workflows/inbound/follow-up-due", content=body, headers={"Content-Type": "application/json"}).status_code, 401)
        signature = "sha256=" + hmac.new(b"test-secret", body.encode(), hashlib.sha256).hexdigest()
        with patch.object(workflow_routes.os, "getenv", return_value="test-secret"):
            response = self.client.post("/api/workflows/inbound/follow-up-due", content=body, headers={"Content-Type": "application/json", "X-Voxora-Signature": signature})
            duplicate = self.client.post("/api/workflows/inbound/follow-up-due", content=body, headers={"Content-Type": "application/json", "X-Voxora-Signature": signature})
        self.assertEqual(response.status_code, 202, response.text)
        self.assertFalse(response.json()["duplicate"])
        self.assertTrue(duplicate.json()["duplicate"])

    def test_additive_schema_bootstrap_keeps_original_leads(self):
        legacy_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        with legacy_engine.begin() as conn:
            conn.execute(text("CREATE TABLE employees (id INTEGER PRIMARY KEY, name VARCHAR(80) NOT NULL, role VARCHAR(100) NOT NULL, instructions TEXT NOT NULL, language VARCHAR(35) NOT NULL, code_mixing BOOLEAN NOT NULL, voice VARCHAR(80) NOT NULL, created_at TIMESTAMP NOT NULL, updated_at TIMESTAMP NOT NULL)"))
            conn.execute(text("CREATE TABLE leads (id INTEGER PRIMARY KEY, employee_id INTEGER NOT NULL, conversation_id VARCHAR(100) NOT NULL, customer_name VARCHAR(100), phone VARCHAR(20), property_type VARCHAR(50), location VARCHAR(150), bhk INTEGER, budget VARCHAR(100), timeline VARCHAR(100), requirements TEXT, status VARCHAR(30) NOT NULL, created_at TIMESTAMP NOT NULL)"))
            conn.execute(text("CREATE TABLE call_recovery_policies (tenant_id VARCHAR(80) PRIMARY KEY, enabled BOOLEAN NOT NULL, timezone VARCHAR(80) NOT NULL, weekdays VARCHAR(32) NOT NULL, start_local VARCHAR(5) NOT NULL, end_local VARCHAR(5) NOT NULL, sip_trunk_id VARCHAR(180), outbound_caller_id VARCHAR(30), updated_at TIMESTAMP NOT NULL)"))
            conn.execute(text("INSERT INTO employees (id,name,role,instructions,language,code_mixing,voice,created_at,updated_at) VALUES (1,'Asha','Sales','Existing','en-IN',0,'Nalini',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
            conn.execute(text("INSERT INTO leads (id,employee_id,conversation_id,status,created_at) VALUES (1,1,'old-call','new',CURRENT_TIMESTAMP)"))
            conn.execute(text("INSERT INTO call_recovery_policies (tenant_id,enabled,timezone,weekdays,start_local,end_local,updated_at) VALUES ('default',1,'UTC','0,1,2,3,4','09:00','17:00',CURRENT_TIMESTAMP)"))
        with patch.object(database, "engine", legacy_engine):
            database.create_database()
        columns = {column["name"] for column in inspect(legacy_engine).get_columns("leads")}
        self.assertTrue({"priority", "intent", "follow_up_at", "notes", "updated_at"}.issubset(columns))
        policy_columns = {column["name"] for column in inspect(legacy_engine).get_columns("call_recovery_policies")}
        self.assertTrue({"lead_outbound_enabled", "sms_sender_number", "business_name", "alert_email", "booking_url"}.issubset(policy_columns))
        with legacy_engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT conversation_id FROM leads WHERE id=1")).scalar_one(), "old-call")
            self.assertEqual(conn.execute(text("SELECT enabled,lead_outbound_enabled FROM call_recovery_policies WHERE tenant_id='default'")).one(), (1, 0))
        legacy_engine.dispose()


if __name__ == "__main__":
    unittest.main()
