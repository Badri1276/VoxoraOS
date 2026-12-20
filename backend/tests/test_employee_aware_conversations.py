import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database
import employee_routes
import main
from models import Base, Employee


class ProviderResponse:
    def __init__(self, status_code=200, *, json_data=None, content=b""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.content = content

    def json(self):
        return self._json_data


class MockGnaniClient:
    def __init__(self, transcripts=None):
        self.transcripts = iter(transcripts or ["Caller message"])
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return None

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if url.endswith("/stt/v3"):
            return ProviderResponse(
                json_data={"transcript": next(self.transcripts)}
            )
        return ProviderResponse(content=b"mock-wav-audio")


def sarvam_result(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))]
    )


class EmployeeAwareConversationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = create_engine(
            "sqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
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
        with self.Session() as session:
            session.execute(delete(Employee))
            self.employee = Employee(
                name="Asha",
                role="Customer support",
                instructions="Answer billing questions and collect a callback number when needed.",
                language="hi-IN",
                code_mixing=True,
                # Test-only sentinel proves pass-through; all provider calls are mocked.
                voice="Nalini",
            )
            session.add(self.employee)
            session.commit()
            session.refresh(self.employee)
            self.employee_id = self.employee.id

        main.conversation_store.clear()
        main.conversation_employee_ids.clear()
        self.client = TestClient(main.app)
        self.had_http_client = hasattr(main.app.state, "http_client")
        self.original_http_client = getattr(main.app.state, "http_client", None)
        main.app.state.http_client = MockGnaniClient()
        self.addCleanup(self.restore_http_client)

        self.lead_extraction_patch = patch.object(
            main, "extract_lead_from_conversation", return_value=None
        )
        self.lead_extraction_patch.start()
        self.addCleanup(self.lead_extraction_patch.stop)

        self.background_lead_patch = patch.object(
            main, "process_conversation_lead_background"
        )
        self.background_lead_patch.start()
        self.addCleanup(self.background_lead_patch.stop)

        self.key_patch = patch.multiple(
            main,
            GNANI_API_KEY="mock-gnani-key",
            SARVAM_API_KEY="mock-sarvam-key",
        )
        self.key_patch.start()
        self.addCleanup(self.key_patch.stop)

    def restore_http_client(self):
        if self.had_http_client:
            main.app.state.http_client = self.original_http_client
        elif hasattr(main.app.state, "http_client"):
            del main.app.state.http_client

    def test_employee_create_list_and_patch_contract(self):
        created = self.client.post(
            "/api/employees",
            json={
                "name": "Test employee",
                "role": "Customer support",
                "instructions": "Answer customer questions.",
                "language": "en-IN",
                "code_mixing": False,
                "voice": "Nalini",
            },
        )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["tts_model"], "timbre-v2.5")
        self.assertEqual(created.json()["stt_model"], "prisma-v3.0")
        employee_id = created.json()["id"]
        listed = self.client.get("/api/employees")
        self.assertEqual(listed.status_code, 200)
        self.assertIn(employee_id, {item["id"] for item in listed.json()["employees"]})

        updated = self.client.patch(
            f"/api/employees/{employee_id}",
            json={"role": "Sales"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["role"], "Sales")

    def test_tts_model_catalog_switch_and_employee_persistence(self):
        options = self.client.get("/api/employees/tts-options")
        self.assertEqual(options.status_code, 200)
        models = {model["id"]: model for model in options.json()["models"]}
        self.assertEqual(len(models["timbre-v2.5"]["voices"]), 42)
        self.assertEqual(len(models["timbre-v3.0"]["voices"]), 34)
        self.assertNotIn("Shivani", {voice["id"] for voice in models["timbre-v2.5"]["voices"]})

        created = self.client.post("/api/employees", json={
            "name": "TTS selection test", "role": "Support",
            "instructions": "Answer clearly.", "language": "en-IN",
            "voice": "Shivani", "tts_model": "timbre-v3.0",
        })
        self.assertEqual(created.status_code, 201, created.text)
        self.assertEqual((created.json()["tts_model"], created.json()["voice"]), ("timbre-v3.0", "Shivani"))
        self.assertEqual(created.json()["stt_model"], "prisma-v3.0")
        employee_id = created.json()["id"]
        updated = self.client.patch(f"/api/employees/{employee_id}", json={
            "tts_model": "timbre-v2.5", "voice": "Nalini",
        })
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual((updated.json()["tts_model"], updated.json()["voice"]), ("timbre-v2.5", "Nalini"))

        stt_updated = self.client.patch(f"/api/employees/{employee_id}", json={"stt_model": "prisma-v2.5"})
        self.assertEqual(stt_updated.status_code, 200, stt_updated.text)
        self.assertEqual(stt_updated.json()["stt_model"], "prisma-v2.5")
        invalid_stt = self.client.patch(f"/api/employees/{employee_id}", json={"stt_model": "prisma-v4.0"})
        self.assertEqual(invalid_stt.status_code, 422)

    def test_tts_model_voice_mismatch_is_rejected_without_rewriting_saved_config(self):
        payload = {
            "name": "TTS mismatch test", "role": "Support",
            "instructions": "Answer clearly.", "language": "en-IN",
            "voice": "Sneha", "tts_model": "timbre-v2.5",
        }
        rejected = self.client.post("/api/employees", json=payload)
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("Sneha", rejected.json()["detail"])
        self.assertIn("timbre-v2.5", rejected.json()["detail"])

        created = self.client.post("/api/employees", json={**payload, "tts_model": "timbre-v3.0"})
        self.assertEqual(created.status_code, 201, created.text)
        employee_id = created.json()["id"]
        bad_update = self.client.patch(f"/api/employees/{employee_id}", json={"tts_model": "timbre-v2.5"})
        self.assertEqual(bad_update.status_code, 422)
        self.assertEqual((created.json()["tts_model"], created.json()["voice"]), ("timbre-v3.0", "Sneha"))

    def test_voice_conversation_rejects_legacy_model_voice_mismatch_before_provider_call(self):
        with self.Session() as session:
            employee = session.get(Employee, self.employee_id)
            employee.tts_model = "timbre-v2.5"
            employee.voice = "Sneha"
            session.commit()
        response = self.client.post(
            "/api/voice/conversation",
            data={"conversation_id": "invalid-tts-pair", "employee_id": str(self.employee_id)},
            files={"audio": ("sample.wav", b"mock audio", "audio/wav")},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("Sneha", response.json()["detail"])
        self.assertIn("timbre-v2.5", response.json()["detail"])

    def test_prompt_first_employee_draft_uses_async_sarvam_without_saving(self):
        expected = {
            "name": "Asha",
            "role": "Sales",
            "instructions": "Greet callers and ask about their property needs.",
            "language": "te-IN",
            "code_mixing": True,
        }
        completions = AsyncMock(return_value=sarvam_result(json.dumps(expected)))
        sarvam_client = SimpleNamespace(
            chat=SimpleNamespace(completions=completions)
        )
        with (
            patch.object(employee_routes, "AsyncSarvamAI", return_value=sarvam_client) as client_factory,
            patch.dict(os.environ, {"SARVAM_API_KEY": "mock-sarvam-key"}),
        ):
            response = self.client.post(
                "/api/employees/draft",
                json={"prompt": "A Telugu-English property sales assistant."},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), expected)
        client_factory.assert_called_once()
        self.assertIs(
            client_factory.call_args.kwargs["httpx_client"],
            main.app.state.http_client,
        )
        completions.assert_awaited_once()
        with self.Session() as session:
            self.assertEqual(session.query(Employee).count(), 1)

    def test_prompt_first_employee_draft_rejects_short_prompt(self):
        response = self.client.post(
            "/api/employees/draft",
            json={"prompt": "sales"},
        )
        self.assertEqual(response.status_code, 422)

    def test_configured_frontend_can_preflight_patch(self):
        self.assertTrue(main.allowed_frontend_origins)
        response = self.client.options(
            "/api/employees/1",
            headers={
                "Origin": main.allowed_frontend_origins[0],
                "Access-Control-Request-Method": "PATCH",
                "Access-Control-Request-Headers": "content-type",
            },
        )

        self.assertEqual(response.status_code, 200)
        allowed_methods = response.headers["access-control-allow-methods"]
        self.assertIn("PATCH", {method.strip() for method in allowed_methods.split(",")})

    def test_agent_uses_employee_prompt_and_preserves_history(self):
        sarvam_patch = patch.object(main, "SarvamAI")
        sarvam = sarvam_patch.start()
        self.addCleanup(sarvam_patch.stop)
        sarvam.return_value.chat.completions.side_effect = [
            sarvam_result("Namaste, how can I help?"),
            sarvam_result("I can help with billing."),
        ]

        first = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "employee-agent-history",
                "message": "I have a billing question.",
                "employee_id": self.employee_id,
            },
        )
        second = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "employee-agent-history",
                "message": "Can you call me back?",
            },
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        calls = sarvam.return_value.chat.completions.call_args_list
        first_messages = calls[0].kwargs["messages"]
        second_messages = calls[1].kwargs["messages"]
        system_prompt = first_messages[0]["content"]
        self.assertIn("Asha", system_prompt)
        self.assertIn("Customer support", system_prompt)
        self.assertIn("Answer billing questions", system_prompt)
        self.assertIn("Hindi (hi-IN)", system_prompt)
        self.assertIn("Code-mixing is enabled", system_prompt)
        self.assertEqual(len(second_messages), 5)
        self.assertEqual(second_messages[1]["content"], "I have a billing question.")
        self.assertEqual(second_messages[3]["content"], "Can you call me back?")

    def test_unknown_employee_returns_404_on_both_routes(self):
        agent_response = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "unknown-agent",
                "message": "Hello",
                "employee_id": 999999,
            },
        )
        voice_response = self.client.post(
            "/api/voice/conversation",
            data={"conversation_id": "unknown-voice", "employee_id": "999999"},
            files={"audio": ("sample.wav", b"mock audio", "audio/wav")},
        )

        self.assertEqual(agent_response.status_code, 404)
        self.assertEqual(voice_response.status_code, 404)
        self.assertEqual(agent_response.json()["detail"], "Voice employee not found.")
        self.assertEqual(voice_response.json()["detail"], "Voice employee not found.")

    def test_sarvam_internal_error_is_not_returned_to_the_client(self):
        sarvam_patch = patch.object(
            main,
            "SarvamAI",
            side_effect=RuntimeError("provider secret detail"),
        )
        sarvam_patch.start()
        self.addCleanup(sarvam_patch.stop)

        response = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "safe-provider-error",
                "message": "Hello",
                "employee_id": self.employee_id,
            },
        )

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("provider secret detail", response.text)
        self.assertEqual(
            len(main.conversation_store[("default", "safe-provider-error")]),
            1,
        )

    def test_voice_conversation_uses_saved_settings_and_history(self):
        with self.Session() as session:
            employee = session.get(Employee, self.employee_id)
            employee.tts_model = "timbre-v3.0"
            employee.voice = "Sneha"
            session.commit()
        gnani = MockGnaniClient(["First question", "Second question"])
        sarvam_patch = patch.object(main, "SarvamAI")
        sarvam = sarvam_patch.start()
        self.addCleanup(sarvam_patch.stop)
        sarvam.return_value.chat.completions.side_effect = [
            sarvam_result("First answer"),
            sarvam_result("Second answer"),
            sarvam_result("First answer"),
            sarvam_result("Second answer"),
        ]
        main.app.state.http_client = gnani

        with self.assertLogs(main.logger.name, level="INFO") as captured_logs:
            first = self.client.post(
                "/api/voice/conversation",
                data={
                    "conversation_id": "employee-voice-history",
                    "employee_id": str(self.employee_id),
                },
                files={"audio": ("sample.wav", b"mock audio", "audio/wav")},
            )
            second = self.client.post(
                "/api/voice/conversation",
                data={"conversation_id": "employee-voice-history"},
                files={"audio": ("sample.wav", b"mock audio", "audio/wav")},
            )

        logged_text = "\n".join(captured_logs.output)
        self.assertNotIn("First question", logged_text)
        self.assertNotIn("First answer", logged_text)
        self.assertIn("voice_text stage=prisma_transcript characters=", logged_text)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(first.content, b"mock-wav-audio")
        sarvam_calls = sarvam.return_value.chat.completions.call_args_list
        self.assertEqual(len(sarvam_calls[1].kwargs["messages"]), 5)
        self.assertEqual(
            sarvam_calls[1].kwargs["messages"][0]["content"],
            sarvam_calls[0].kwargs["messages"][0]["content"],
        )
        tts_payloads = [kwargs["json"] for url, kwargs in gnani.calls if url.endswith("/tts/inference")]
        self.assertEqual(len(tts_payloads), 2)
        self.assertTrue(
            all(payload["voice"] == "Sneha" for payload in tts_payloads)
        )
        self.assertTrue(all(payload["model"] == "timbre-v3.0" for payload in tts_payloads))
        self.assertTrue(all(payload["language"] == "hi-IN" for payload in tts_payloads))
        stt_payloads = [kwargs["data"] for url, kwargs in gnani.calls if url.endswith("/stt/v3")]
        self.assertTrue(all(payload["model"] == "prisma-v3.0" for payload in stt_payloads))
        self.assertTrue(all(payload["language_code"] == "indic-auto" for payload in stt_payloads))

    def test_legacy_agent_prompt_and_endpoint_registration_are_preserved(self):
        sarvam_patch = patch.object(main, "SarvamAI")
        sarvam = sarvam_patch.start()
        self.addCleanup(sarvam_patch.stop)
        sarvam.return_value.chat.completions.side_effect = [
            sarvam_result("Hello"),
            sarvam_result("Legacy voice answer"),
        ]
        response = self.client.post(
            "/api/agent/respond",
            json={"conversation_id": "legacy-agent", "message": "Hello"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "real estate sales assistant in Hyderabad",
            sarvam.return_value.chat.completions.call_args.kwargs["messages"][0]["content"],
        )

        gnani = MockGnaniClient(["Legacy transcript"])
        main.app.state.http_client = gnani
        legacy_voice = self.client.post(
            "/api/voice/conversation",
            data={"conversation_id": "legacy-voice"},
            files={"audio": ("sample.wav", b"mock audio", "audio/wav")},
        )
        self.assertEqual(legacy_voice.status_code, 200)
        self.assertEqual(
            sarvam.return_value.chat.completions.call_args.kwargs["messages"][0]["content"],
            main.conversation_store[("default", "legacy-voice")][0]["content"],
        )
        tts_payload = next(
            kwargs["json"]
            for url, kwargs in gnani.calls
            if url.endswith("/tts/inference")
        )
        self.assertEqual(tts_payload["voice"], "Yukti")
        self.assertEqual(tts_payload["language"], "te-IN")

        registered_paths = set(main.app.openapi()["paths"])
        self.assertTrue(
            {
                "/api/voice/transcribe",
                "/api/voice/speak",
                "/api/voice/echo",
                "/api/voice/conversation",
                "/api/agent/respond",
            }.issubset(registered_paths)
        )

    def test_employee_specific_voice_cannot_change_mid_conversation(self):
        with self.Session() as session:
            other = Employee(
                name="Ravi",
                role="Sales",
                instructions="Answer sales questions.",
                language="en-IN",
                code_mixing=False,
                voice="Nalini",
            )
            session.add(other)
            session.commit()
            other_id = other.id

        sarvam_patch = patch.object(main, "SarvamAI")
        sarvam = sarvam_patch.start()
        sarvam.return_value.chat.completions.return_value = sarvam_result("Hello")
        self.addCleanup(sarvam_patch.stop)
        first = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "bound-conversation",
                "message": "Hello",
                "employee_id": self.employee_id,
            },
        )
        self.assertEqual(first.status_code, 200)
        self.assertIn(
            "Code-mixing is enabled",
            sarvam.return_value.chat.completions.call_args.kwargs["messages"][0]["content"],
        )
        mismatch = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "bound-conversation",
                "message": "Continue",
                "employee_id": other_id,
            },
        )
        self.assertEqual(mismatch.status_code, 409)

        no_mix = self.client.post(
            "/api/agent/respond",
            json={
                "conversation_id": "no-mix-conversation",
                "message": "Hello",
                "employee_id": other_id,
            },
        )
        self.assertEqual(no_mix.status_code, 200)
        self.assertIn(
            "Code-mixing is disabled",
            sarvam.return_value.chat.completions.call_args.kwargs["messages"][0]["content"],
        )


if __name__ == "__main__":
    unittest.main()
