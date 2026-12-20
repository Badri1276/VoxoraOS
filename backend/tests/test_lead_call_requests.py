import asyncio
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

import lead_call_routes
import lead_call_service
import main
from database import Base, get_db
from call_recovery import _business_open
from models import (
    CallRecord,
    CallRecoveryConsent,
    CallRecoveryPolicy,
    Employee,
    Lead,
    LeadCallAuthorization,
    LeadCallJob,
    WorkflowEvent,
)


class LeadCallRequestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.temp.name, "lead-call.sqlite")
        self.engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False, "timeout": 10},
            poolclass=NullPool,
        )
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine, autoflush=False)

        def override_get_db():
            session = self.Session()
            try:
                yield session
            finally:
                session.close()

        self.old_override = main.app.dependency_overrides.get(get_db)
        main.app.dependency_overrides[get_db] = override_get_db
        self.client = TestClient(main.app)
        self.business_open_patch = patch.object(lead_call_routes, "_business_open", return_value=True)
        self.business_open_patch.start()
        self.tenant_id = "lead-call-test"
        self.tenant_key = "test-tenant-key-with-more-than-32-bytes"
        self.env_patch = patch.dict(os.environ, {
            "VOXORA_TENANT_KEYS": json.dumps({self.tenant_id: self.tenant_key}),
            "LIVEKIT_URL": "wss://livekit.example.invalid",
            "LIVEKIT_API_KEY": "test-only-api-key",
            "LIVEKIT_API_SECRET": "test-only-api-secret",
            "LEAD_CALL_DISPATCH_ENABLED": "false",
        })
        self.env_patch.start()
        with self.Session() as db:
            employee = Employee(
                tenant_id=self.tenant_id,
                name="Test Employee",
                role="Sales",
                instructions="Use confirmed facts.",
                language="en-IN",
                code_mixing=False,
                voice="Kaveri",
                tts_model="timbre-v2.5",
                stt_model="prisma-v3.0",
                is_active=True,
            )
            db.add(employee)
            db.flush()
            self.employee_id = employee.id
            lead = Lead(
                tenant_id=self.tenant_id,
                employee_id=employee.id,
                conversation_id="lead-form-test",
                customer_name="Example Lead",
                phone="+14155550124",
                requirements="Asking about a service.",
            )
            db.add(lead)
            db.add(CallRecoveryPolicy(
                tenant_id=self.tenant_id,
                enabled=True,
                lead_outbound_enabled=True,
                timezone="UTC",
                weekdays="0,1,2,3,4,5,6",
                start_local="00:00",
                end_local="23:59",
                sip_trunk_id="test-outbound-trunk",
                outbound_caller_id="+14155550123",
            ))
            db.commit()
            self.lead_id = lead.id

    def tearDown(self):
        self.env_patch.stop()
        self.business_open_patch.stop()
        main.app.dependency_overrides.pop(get_db, None)
        if self.old_override is not None:
            main.app.dependency_overrides[get_db] = self.old_override
        self.engine.dispose()
        self.temp.cleanup()

    @property
    def headers(self):
        return {
            "X-Voxora-Tenant-Id": self.tenant_id,
            "X-Voxora-Tenant-Key": self.tenant_key,
        }

    def body(self, **overrides):
        body = {
            "lead_id": self.lead_id,
            "employee_id": self.employee_id,
            "consent": {
                "granted": True,
                "text": lead_call_routes.LEAD_CALL_CONSENT_TEXT,
                "version": lead_call_routes.LEAD_CALL_CONSENT_VERSION,
            },
        }
        body.update(overrides)
        return body

    def post_request(self, key=None, body=None, headers=None):
        request_headers = dict(self.headers)
        request_headers["Idempotency-Key"] = str(key or uuid4())
        request_headers.update(headers or {})
        return self.client.post(
            "/api/lead-call-requests",
            json=body or self.body(),
            headers=request_headers,
        )

    def test_valid_consent_creates_atomic_authorization_call_record_and_job(self):
        key = uuid4()
        response = self.post_request(key)
        self.assertEqual(response.status_code, 201, response.text)
        data = response.json()
        self.assertEqual(data["authorization_outcome"], "authorized")
        self.assertEqual(data["state"], "authorized")
        self.assertFalse(data["dispatch_enabled"])
        self.assertFalse(data["duplicate"])
        with self.Session() as db:
            auth = db.scalar(select(LeadCallAuthorization).where(LeadCallAuthorization.request_id == data["request_id"]))
            job = db.scalar(select(LeadCallJob).where(LeadCallJob.authorization_id == auth.id))
            call = db.scalar(select(CallRecord).where(CallRecord.call_id == data["call_id"]))
            self.assertEqual(auth.consent_text, lead_call_routes.LEAD_CALL_CONSENT_TEXT)
            self.assertEqual(auth.consent_version, lead_call_routes.LEAD_CALL_CONSENT_VERSION)
            self.assertEqual(auth.consent_source, lead_call_routes.CONSENT_SOURCE)
            self.assertTrue(auth.consent_granted)
            self.assertIsNotNone(auth.consent_captured_at)
            self.assertEqual(job.status, "authorized")
            self.assertEqual(call.status, "authorized")
            self.assertEqual(call.lead_id, self.lead_id)

    def test_missing_or_invalid_consent_is_recorded_but_creates_no_call_or_job(self):
        cases = [
            None,
            {"granted": False, "text": lead_call_routes.LEAD_CALL_CONSENT_TEXT, "version": lead_call_routes.LEAD_CALL_CONSENT_VERSION},
            {"granted": True, "text": "I agree to terms.", "version": lead_call_routes.LEAD_CALL_CONSENT_VERSION},
            {"granted": True, "text": lead_call_routes.LEAD_CALL_CONSENT_TEXT, "version": "old-version"},
        ]
        for evidence in cases:
            response = self.post_request(body=self.body(consent=evidence))
            self.assertEqual(response.status_code, 403, response.text)
            self.assertEqual(response.json()["authorization_outcome"], "denied")
            self.assertEqual(response.json()["authorization_reason"], "explicit_consent_missing_or_invalid")
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallAuthorization).count(), len(cases))
            self.assertEqual(db.query(CallRecord).count(), 0)
            self.assertEqual(db.query(LeadCallJob).count(), 0)

    def test_tenant_mismatch_is_not_disclosed(self):
        with self.Session() as db:
            foreign = Lead(
                tenant_id="another-tenant", employee_id=self.employee_id,
                conversation_id="foreign", customer_name="Hidden",
                phone="+14155550124",
            )
            db.add(foreign)
            db.commit()
            foreign_id = foreign.id
        response = self.post_request(body=self.body(lead_id=foreign_id))
        self.assertEqual(response.status_code, 404)

    def test_authentication_and_idempotency_key_are_required(self):
        response = self.client.post("/api/lead-call-requests", json=self.body(), headers=self.headers)
        self.assertEqual(response.status_code, 422)
        response = self.client.post(
            "/api/lead-call-requests",
            json=self.body(),
            headers={**self.headers, "Idempotency-Key": "not-a-uuid"},
        )
        self.assertEqual(response.status_code, 422)
        response = self.client.post(
            "/api/lead-call-requests",
            json=self.body(),
            headers={"Idempotency-Key": str(uuid4())},
        )
        self.assertEqual(response.status_code, 401)

    def test_development_default_tenant_fallback_allows_lead_call_api_without_key(self):
        with self.Session() as db:
            employee = Employee(
                tenant_id="default", name="Default Employee", role="Sales",
                instructions="", language="en-US", voice="TestVoice", is_active=True,
            )
            db.add(employee)
            db.flush()
            lead = Lead(
                tenant_id="default", employee_id=employee.id,
                conversation_id="default-tenant-lead", customer_name="Default Lead",
                phone="+14155550124", requirements="Test enquiry",
            )
            db.add(lead)
            db.add(CallRecoveryPolicy(
                tenant_id="default", enabled=False, lead_outbound_enabled=True, timezone="UTC",
                weekdays="0,1,2,3,4,5,6", start_local="00:00", end_local="23:59",
                sip_trunk_id="dev-trunk", outbound_caller_id="+14155550123",
            ))
            db.commit()
            default_employee_id, default_lead_id = employee.id, lead.id
        with patch.dict(os.environ, {"VOXORA_TENANT_KEYS": "", "VOXORA_ENVIRONMENT": "development"}):
            response = self.client.post(
                "/api/lead-call-requests",
                json={
                    "lead_id": default_lead_id,
                    "employee_id": default_employee_id,
                    "consent": {
                        "granted": True,
                        "text": lead_call_routes.LEAD_CALL_CONSENT_TEXT,
                        "version": lead_call_routes.LEAD_CALL_CONSENT_VERSION,
                    },
                },
                headers={"Idempotency-Key": str(uuid4())},
            )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["authorization_outcome"], "authorized")

    def test_production_default_tenant_still_requires_credentials(self):
        with patch.dict(os.environ, {"VOXORA_TENANT_KEYS": "", "VOXORA_ENVIRONMENT": "production"}):
            response = self.client.post(
                "/api/lead-call-requests",
                json=self.body(),
                headers={"Idempotency-Key": str(uuid4())},
            )
        self.assertEqual(response.status_code, 503)

    def test_concurrent_form_replays_create_one_lead_and_event(self):
        submission_id = "lead-form-" + str(uuid4())
        form = {
            "employee_id": self.employee_id,
            "conversation_id": submission_id,
            "customer_name": "Concurrent Form Lead",
            "phone": "+14155550124",
            "email": "concurrent@example.com",
            "requirements": "Interested in a consultation.",
        }
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(
                lambda _: TestClient(main.app).post("/api/leads", json=form, headers=self.headers),
                range(2),
            ))
        self.assertTrue(all(response.status_code == 201 for response in responses), [r.text for r in responses])
        self.assertEqual({response.json()["id"] for response in responses}, {responses[0].json()["id"]})
        with self.Session() as db:
            self.assertEqual(db.query(Lead).filter(Lead.conversation_id == submission_id).count(), 1)
            self.assertEqual(db.query(WorkflowEvent).filter(WorkflowEvent.event_key == f"{self.tenant_id}:lead-created:{responses[0].json()['id']}").count(), 1)

    def test_inactive_employee_is_denied(self):
        with self.Session() as db:
            employee = db.get(Employee, self.employee_id)
            employee.is_active = False
            db.commit()
        response = self.post_request()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["authorization_reason"], "employee_inactive")

    def test_lead_employee_mismatch_is_denied(self):
        with self.Session() as db:
            other = Employee(
                tenant_id=self.tenant_id, name="Other", role="Sales",
                instructions="", language="en-IN", voice="Kaveri",
            )
            db.add(other)
            db.commit()
            other_id = other.id
        response = self.post_request(body=self.body(employee_id=other_id))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["authorization_reason"], "employee_not_assigned_to_lead")

    def test_dnd_blocks_without_treating_recovery_consent_as_form_consent(self):
        with self.Session() as db:
            db.add(CallRecoveryConsent(
                tenant_id=self.tenant_id, phone="+14155550124", callback_consent=False,
                do_not_call=True, consent_source="test DNC",
            ))
            db.commit()
        response = self.post_request()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["authorization_reason"], "do_not_call")

    def test_calling_hours_violation_is_denied(self):
        with patch.object(lead_call_routes, "_business_open", return_value=False):
            response = self.post_request()
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["authorization_reason"], "outside_calling_hours")

    def test_invalid_phone_and_missing_sip_configuration_are_denied(self):
        with self.Session() as db:
            lead = db.get(Lead, self.lead_id)
            lead.phone = "not-e164"
            db.commit()
        response = self.post_request()
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["authorization_reason"], "invalid_or_missing_e164_phone")
        with self.Session() as db:
            lead = db.get(Lead, self.lead_id)
            lead.phone = "+14155550124"
            policy = db.get(CallRecoveryPolicy, self.tenant_id)
            policy.sip_trunk_id = None
            db.commit()
        response = self.post_request()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["authorization_reason"], "outbound_sip_not_configured")

    def test_missing_call_policy_fails_closed(self):
        with self.Session() as db:
            db.delete(db.get(CallRecoveryPolicy, self.tenant_id))
            db.commit()
        response = self.post_request()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["authorization_reason"], "lead_outbound_disabled")
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallJob).count(), 0)

    def test_valid_consent_with_tenant_outbound_disabled_creates_no_call_or_job(self):
        with self.Session() as db:
            policy = db.get(CallRecoveryPolicy, self.tenant_id)
            policy.lead_outbound_enabled = False
            db.commit()

        response = self.post_request()

        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["authorization_outcome"], "denied")
        self.assertEqual(response.json()["authorization_reason"], "lead_outbound_disabled")
        with self.Session() as db:
            auth = db.query(LeadCallAuthorization).one()
            self.assertTrue(auth.consent_granted)
            self.assertEqual(auth.authorization_status, "denied")
            self.assertEqual(db.query(CallRecord).count(), 0)
            self.assertEqual(db.query(LeadCallJob).count(), 0)

    def test_lead_outbound_gate_is_independent_from_recovery_policy(self):
        config = {
            "timezone": "UTC",
            "weekdays": [0, 1, 2, 3, 4, 5, 6],
            "start_local": "00:00",
            "end_local": "23:59",
            "sip_trunk_id": "test-outbound-trunk",
            "outbound_caller_id": "+14155550123",
        }
        recovery_off = self.client.put(
            "/api/calls/recovery/policy",
            json={**config, "enabled": False, "lead_outbound_enabled": True},
            headers=self.headers,
        )
        self.assertEqual(recovery_off.status_code, 200, recovery_off.text)
        self.assertFalse(recovery_off.json()["enabled"])
        self.assertTrue(recovery_off.json()["lead_outbound_enabled"])
        authorized = self.post_request()
        self.assertEqual(authorized.status_code, 201, authorized.text)
        self.assertEqual(authorized.json()["authorization_outcome"], "authorized")

        recovery_updated = self.client.put(
            "/api/calls/recovery/policy",
            json={**config, "enabled": True},
            headers=self.headers,
        )
        self.assertEqual(recovery_updated.status_code, 200, recovery_updated.text)
        self.assertTrue(recovery_updated.json()["enabled"])
        self.assertTrue(recovery_updated.json()["lead_outbound_enabled"])

        lead_calls_off = self.client.put(
            "/api/calls/recovery/policy",
            json={**config, "enabled": True, "lead_outbound_enabled": False},
            headers=self.headers,
        )
        self.assertEqual(lead_calls_off.status_code, 200, lead_calls_off.text)
        self.assertTrue(lead_calls_off.json()["enabled"])
        self.assertFalse(lead_calls_off.json()["lead_outbound_enabled"])
        denied = self.post_request()
        self.assertEqual(denied.status_code, 409, denied.text)
        self.assertEqual(denied.json()["authorization_reason"], "lead_outbound_disabled")

    def test_24_hour_tenant_schedule_accepts_end_of_day_and_last_minute(self):
        policy = CallRecoveryPolicy(
            tenant_id=self.tenant_id,
            enabled=False,
            lead_outbound_enabled=True,
            timezone="Asia/Kolkata",
            weekdays="0,1,2,3,4,5,6",
            start_local="00:00",
            end_local="24:00",
        )
        response = self.client.put(
            "/api/calls/recovery/policy",
            json={
                "enabled": False,
                "lead_outbound_enabled": True,
                "timezone": "Asia/Kolkata",
                "weekdays": [0, 1, 2, 3, 4, 5, 6],
                "start_local": "00:00",
                "end_local": "24:00",
                "sip_trunk_id": "test-outbound-trunk",
                "outbound_caller_id": "+14155550123",
            },
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["enabled"])
        self.assertTrue(response.json()["lead_outbound_enabled"])
        self.assertTrue(_business_open(policy, datetime(2026, 12, 6, 18, 29, tzinfo=timezone.utc)))

    def test_livekit_configuration_missing_is_denied(self):
        with patch.dict(os.environ, {"LIVEKIT_URL": "", "LIVEKIT_API_KEY": "", "LIVEKIT_API_SECRET": ""}):
            response = self.post_request()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["authorization_reason"], "livekit_configuration_missing")

    def test_idempotency_returns_existing_request_and_conflicts_on_changed_payload(self):
        key = uuid4()
        first = self.post_request(key)
        replay = self.post_request(key)
        changed = self.post_request(key, body=self.body(consent={
            "granted": True,
            "text": "Different consent wording",
            "version": lead_call_routes.LEAD_CALL_CONSENT_VERSION,
        }))
        self.assertEqual(first.status_code, 201)
        self.assertEqual(replay.status_code, 200)
        self.assertTrue(replay.json()["duplicate"])
        self.assertEqual(replay.json()["request_id"], first.json()["request_id"])
        self.assertEqual(changed.status_code, 409)
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallAuthorization).count(), 1)
            self.assertEqual(db.query(LeadCallJob).count(), 1)
            self.assertEqual(db.query(CallRecord).count(), 1)

    def test_response_timeout_replay_with_original_uuid_returns_existing_authorization(self):
        key = uuid4()
        with patch.object(lead_call_routes, "_response", side_effect=TimeoutError("simulated lost response")):
            with self.assertRaises(TimeoutError):
                self.post_request(key)

        retry = self.post_request(key)
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertTrue(retry.json()["duplicate"])
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallAuthorization).count(), 1)
            self.assertEqual(db.query(LeadCallJob).count(), 1)
            self.assertEqual(db.query(CallRecord).count(), 1)

    def test_concurrent_duplicate_requests_create_one_durable_job(self):
        key = uuid4()
        headers = {**self.headers, "Idempotency-Key": str(key)}
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(
                lambda _: TestClient(main.app).post(
                    "/api/lead-call-requests", json=self.body(), headers=headers,
                ),
                range(2),
            ))
        self.assertTrue(all(response.status_code in {200, 201} for response in responses), [r.text for r in responses])
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallAuthorization).count(), 1)
            self.assertEqual(db.query(LeadCallJob).count(), 1)
            self.assertEqual(db.query(CallRecord).count(), 1)

    def test_transaction_failure_rolls_back_auth_call_and_job(self):
        from sqlalchemy.orm import Session
        original_commit = Session.commit

        def fail_commit(session):
            if any(isinstance(item, LeadCallJob) for item in session.new):
                raise SQLAlchemyError("injected test failure")
            return original_commit(session)

        with patch.object(Session, "commit", fail_commit):
            response = self.post_request()
        self.assertEqual(response.status_code, 500)
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallAuthorization).count(), 0)
            self.assertEqual(db.query(LeadCallJob).count(), 0)
            self.assertEqual(db.query(CallRecord).count(), 0)

    def test_request_survives_new_session_and_dispatch_gate_defaults_off(self):
        response = self.post_request()
        request_id = response.json()["request_id"]
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallJob).count(), 1)
        status_response = self.client.get(f"/api/lead-call-requests/{request_id}", headers=self.headers)
        self.assertEqual(status_response.status_code, 200)
        self.assertEqual(status_response.json()["state"], "authorized")
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.dict(os.environ, {"LEAD_CALL_DISPATCH_ENABLED": ""}), \
             patch("livekit.api.LiveKitAPI") as livekit_api:
            asyncio.run(lead_call_service.dispatch_due_lead_calls())
        livekit_api.assert_not_called()
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallJob).one().status, "authorized")

    def test_worker_lifecycle_paths_correlate_room_participant_and_finish_state(self):
        created = self.post_request()
        data = created.json()
        room_name = "voxora-lead-test-room"
        participant_identity = "lead-customer-test"
        with self.Session() as db:
            job = db.query(LeadCallJob).one()
            job.status = "dialing"
            job.room_name = room_name
            job.participant_identity = participant_identity
            db.commit()
        started = self.client.post(
            f"/api/lead-call-requests/{data['request_id']}/started",
            json={"room_name": room_name, "participant_identity": participant_identity, "sip_call_id": "sip-call-test"},
            headers=self.headers,
        )
        self.assertEqual(started.status_code, 200, started.text)
        self.assertEqual(started.json()["state"], "active")
        with self.Session() as db:
            call = db.query(CallRecord).one()
            self.assertEqual(call.status, "in_progress")
            job = db.query(LeadCallJob).one()
            self.assertEqual(job.sip_call_id, "sip-call-test")
        finished = self.client.post(
            f"/api/lead-call-requests/{data['request_id']}/finished",
            json={"status": "completed"},
            headers=self.headers,
        )
        self.assertEqual(finished.status_code, 200, finished.text)
        self.assertEqual(finished.json()["state"], "completed")
        with self.Session() as db:
            self.assertEqual(db.query(CallRecord).one().status, "completed")
            self.assertEqual(db.query(LeadCallJob).one().status, "completed")

    def test_dispatch_uses_lead_form_metadata_and_livekit_result(self):
        response = self.post_request()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock(return_value=SimpleNamespace(sip_call_id="sip-id-test"))
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch.object(lead_call_service, "_business_open", return_value=True), \
             patch.dict(os.environ, {"LIVEKIT_AGENT_DEPLOYMENT": "local-dev"}), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(lead_call_service._dispatch_one(1))
        dispatch = fake_lk.agent_dispatch.create_dispatch.await_args.args[0]
        self.assertEqual(dispatch.deployment, "local-dev")
        metadata = json.loads(dispatch.metadata)
        self.assertEqual(metadata["direction"], "lead_form")
        self.assertEqual(metadata["lead_id"], self.lead_id)
        self.assertEqual(metadata["authorization_id"], response.json()["request_id"])
        self.assertEqual(metadata["enquiry"], "Asking about a service.")
        sip = fake_lk.sip.create_sip_participant.await_args.args[0]
        self.assertEqual(sip.sip_trunk_id, "test-outbound-trunk")
        self.assertEqual(sip.sip_number, "+14155550123")
        self.assertEqual(sip.sip_call_to, "+14155550124")
        self.assertTrue(sip.wait_until_answered)
        self.assertEqual(sip.ringing_timeout.seconds, 30)
        with self.Session() as db:
            job = db.query(LeadCallJob).one()
            self.assertEqual(job.status, "dialing")
            self.assertEqual(job.sip_call_id, "sip-id-test")

    def test_dispatch_blocks_when_authorized_destination_changes_before_dial(self):
        self.post_request()
        with self.Session() as db:
            db.get(Lead, self.lead_id).phone = "+14155550999"
            db.commit()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock()
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(lead_call_service._dispatch_one(1))
        fake_lk.room.create_room.assert_not_awaited()
        fake_lk.sip.create_sip_participant.assert_not_awaited()
        with self.Session() as db:
            job = db.query(LeadCallJob).one()
            self.assertEqual(job.status, "blocked")
            self.assertEqual(job.reason, "authorization_or_policy_changed_before_dispatch")

    def test_dispatch_blocks_if_sip_configuration_changes_during_room_setup(self):
        self.post_request()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()

        async def change_trunk_after_initial_dispatch_check(_request):
            with self.Session() as db:
                db.get(CallRecoveryPolicy, self.tenant_id).sip_trunk_id = "changed-trunk"
                db.commit()

        fake_lk.agent_dispatch.create_dispatch = AsyncMock(side_effect=change_trunk_after_initial_dispatch_check)
        fake_lk.sip.create_sip_participant = AsyncMock()
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch.object(lead_call_service, "_business_open", return_value=True), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(lead_call_service._dispatch_one(1))

        fake_lk.sip.create_sip_participant.assert_not_awaited()
        with self.Session() as db:
            job = db.query(LeadCallJob).one()
            self.assertEqual(job.status, "blocked")
            self.assertEqual(job.reason, "authorization_or_policy_changed_before_sip")

    def test_concurrent_dispatch_claims_a_lead_call_once(self):
        self.post_request()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock(return_value=SimpleNamespace(sip_call_id="one-sip-id"))
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)

        async def dispatch_twice():
            await asyncio.gather(
                lead_call_service._dispatch_one(1),
                lead_call_service._dispatch_one(1),
            )

        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch.object(lead_call_service, "_business_open", return_value=True), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(dispatch_twice())
        self.assertEqual(fake_lk.sip.create_sip_participant.await_count, 1)
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallJob).one().attempts, 1)

    def test_ambiguous_sip_result_is_never_retried(self):
        self.post_request()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock(side_effect=TimeoutError())
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch.object(lead_call_service, "_business_open", return_value=True), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(lead_call_service._dispatch_one(1))
            asyncio.run(lead_call_service._dispatch_one(1))
        self.assertEqual(fake_lk.sip.create_sip_participant.await_count, 1)
        with self.Session() as db:
            self.assertEqual(db.query(LeadCallJob).one().status, "outcome_unknown")

    def test_definitive_sip_rejection_is_persisted_and_never_retried(self):
        from livekit import api

        self.post_request()
        fake_lk = MagicMock()
        fake_lk.room.create_room = AsyncMock()
        fake_lk.agent_dispatch.create_dispatch = AsyncMock()
        fake_lk.sip.create_sip_participant = AsyncMock(side_effect=api.SipCallError(
            "sip_error", "Call failed", status=400,
            metadata={"sip_status_code": "603", "sip_status": "Decline"},
        ))
        fake_lk.__aenter__ = AsyncMock(return_value=fake_lk)
        fake_lk.__aexit__ = AsyncMock(return_value=None)
        with patch.object(lead_call_service, "SessionLocal", self.Session), \
             patch.object(lead_call_service, "lead_call_dispatch_enabled", return_value=True), \
             patch.object(lead_call_service, "_business_open", return_value=True), \
             patch("livekit.api.LiveKitAPI", return_value=fake_lk):
            asyncio.run(lead_call_service._dispatch_one(1))
            asyncio.run(lead_call_service._dispatch_one(1))
        self.assertEqual(fake_lk.sip.create_sip_participant.await_count, 1)
        with self.Session() as db:
            job = db.query(LeadCallJob).one()
            call = db.query(CallRecord).one()
            self.assertEqual(job.status, "failed")
            self.assertEqual(job.reason, "sip_603_rejected")
            self.assertEqual(call.status, "failed")


if __name__ == "__main__":
    unittest.main()
