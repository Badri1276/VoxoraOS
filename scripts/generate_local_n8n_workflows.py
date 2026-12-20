"""Generate inactive, local-only Workflow 1 imports with messaging intercepted."""

from __future__ import annotations

import json
import uuid
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "automation" / "local-n8n" / "workflows"


def node(name: str, kind: str, x: int, y: int, parameters: dict, **extra: object) -> dict:
    return {
        "parameters": parameters,
        "id": str(uuid.uuid4()),
        "name": name,
        "type": f"n8n-nodes-base.{kind}",
        "typeVersion": extra.pop("typeVersion", 2),
        "position": [x, y],
        **extra,
    }


def code(name: str, x: int, y: int, source: str, **extra: object) -> dict:
    return node(name, "code", x, y, {"mode": "runOnceForAllItems", "jsCode": source}, **extra)


def hmac_node(name: str, x: int, y: int, *, binary: bool, property_name: str, value: str | None = None) -> dict:
    parameters = {"action": "hmac", "dataPropertyName": property_name}
    if binary:
        parameters["binaryData"] = True
    else:
        parameters["value"] = value
    return node(name, "crypto", x, y, parameters, typeVersion=2,
                notes="Assign the dedicated local-only Crypto credential before testing.")


def if_node(name: str, x: int, y: int, conditions: list[dict]) -> dict:
    return node(
        name,
        "if",
        x,
        y,
        {
            "conditions": {
                "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                "conditions": conditions,
                "combinator": "and",
            },
            "options": {},
        },
        typeVersion=2.3,
    )


def boolean_condition(name: str, expression: str, expected: bool = True) -> dict:
    return {
        "id": name,
        "leftValue": expression,
        "rightValue": True,
        "operator": {"type": "boolean", "operation": "true" if expected else "false"},
    }


def respond(name: str, x: int, y: int, body: object, status: object = 202) -> dict:
    return node(
        name,
        "respondToWebhook",
        x,
        y,
        {"respondWith": "json", "responseBody": body, "options": {"responseCode": status}},
        typeVersion=1.5,
    )


VERIFY_EVENT = r'''const item = $input.first();
const headers = item.json.headers || {};
const supplied = headers['x-voxora-signature'] || headers['X-Voxora-Signature'];
const signatureFormatValid = typeof supplied === 'string' && /^sha256=[0-9a-f]{64}$/.test(supplied);
const event = item.json.body;
const object = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const nonempty = (v) => typeof v === 'string' && v.trim().length > 0;
const envelopeValid = object(event) && event.schema_version === '1.0' && nonempty(event.event_id) && nonempty(event.event_key) && nonempty(event.tenant_id) && nonempty(event.event_type) && nonempty(event.source) && nonempty(event.occurred_at) && !Number.isNaN(Date.parse(event.occurred_at)) && object(event.data);
const missedCallValid = envelopeValid && event.event_type === 'call.missed' && event.data.tenant_id === event.tenant_id && nonempty(event.data.call_id) && Number.isInteger(event.data.employee_id) && event.data.employee_id > 0 && event.data.status === 'missed' && typeof event.data.phone === 'string' && /^\+[1-9]\d{7,14}$/.test(event.data.phone.trim());
return [{ json: { signatureFormatValid, envelopeValid, missedCallValid, event, signature: supplied }, binary: item.binary }];'''

COMPARE_GATEWAY_HMAC = r'''const item = $input.first();
const supplied = item.json.signature, calculated = item.json.hmacDigest;
const expected = typeof calculated === 'string' ? 'sha256=' + calculated : '';
let signatureValid = item.json.signatureFormatValid === true && supplied.length === expected.length;
if (signatureValid) { let diff = 0; for (let i = 0; i < supplied.length; i++) diff |= supplied.charCodeAt(i) ^ expected.charCodeAt(i); signatureValid = diff === 0; }
const responseCode = !signatureValid ? 401 : !item.json.envelopeValid ? 400 : !item.json.missedCallValid ? 422 : 202;
const error = !signatureValid ? 'Invalid or missing signature' : !item.json.envelopeValid ? 'Malformed canonical event envelope' : !item.json.missedCallValid ? 'Unsupported event type or invalid missed-call data' : null;
return [{ json: { ...item.json, signatureValid, responseCode, error }, binary: item.binary }];'''

RESCUE_NORMALIZE = r'''const item = $input.first();
const headers = item.json.headers || {};
const supplied = headers['x-voxora-signature'] || headers['X-Voxora-Signature'];
const signatureFormatValid = typeof supplied === 'string' && /^sha256=[0-9a-f]{64}$/.test(supplied);
const envelope = item.json.body;
const data = envelope && envelope.data && typeof envelope.data === 'object' && !Array.isArray(envelope.data) ? envelope.data : {};
const nonempty = (v) => typeof v === 'string' && v.trim().length > 0;
const object = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const envelopeValid = object(envelope) && envelope.schema_version === '1.0' && nonempty(envelope.event_id) && nonempty(envelope.event_key) && nonempty(envelope.tenant_id) && nonempty(envelope.event_type) && nonempty(envelope.source) && nonempty(envelope.occurred_at) && !Number.isNaN(Date.parse(envelope.occurred_at)) && object(envelope.data);
const supported = envelopeValid && envelope.event_type === 'call.missed';
const phone = typeof data.phone === 'string' ? data.phone.trim() : '';
const identifiersValid = nonempty(data.call_id) && Number.isInteger(data.employee_id) && data.employee_id > 0 && data.tenant_id === envelope.tenant_id && data.status === 'missed' && /^\+[1-9]\d{7,14}$/.test(phone);
const is_valid_missed = supported && identifiersValid;
const rejection_status = !envelopeValid ? 400 : !supported || !identifiersValid ? 422 : null;
const rejection_message = !envelopeValid ? 'Malformed canonical event envelope' : !supported ? 'Unsupported event type' : !identifiersValid ? 'Missing or mismatched missed-call identifiers' : null;
return [{ json: { signatureFormatValid, signature: supplied, is_valid_missed, rejection_status, rejection_message, event_id: envelope?.event_id || '', event_key: envelope?.event_key || '', tenant_id: envelope?.tenant_id || '', event_type: envelope?.event_type || '', caller_number: phone, caller_name: data.customer_name || 'Unknown Caller', business_number: '', call_status: data.status || 'unknown', source: envelope?.source || 'unknown', timestamp: envelope?.occurred_at || '', sms_consent: data.sms_consent === true, callback_consent: data.callback_consent === true, do_not_call: data.do_not_call === true, recovery_enabled: data.recovery_enabled === true, business_hours: data.business_hours || null, business_name: data.business_name || '', sms_sender_number: data.sms_sender_number || '', alert_email: data.alert_email || '', booking_url: data.booking_url || '' }, binary: item.binary }];'''

COMPARE_RESCUE_HMAC = r'''const item = $input.first();
const supplied = item.json.signature, calculated = item.json.hmacDigest;
const expected = typeof calculated === 'string' ? 'sha256=' + calculated : '';
let signatureValid = item.json.signatureFormatValid === true && supplied.length === expected.length;
if (signatureValid) { let diff = 0; for (let i = 0; i < supplied.length; i++) diff |= supplied.charCodeAt(i) ^ expected.charCodeAt(i); signatureValid = diff === 0; }
const is_valid_missed = signatureValid && item.json.is_valid_missed === true;
const rejection_status = !signatureValid ? 401 : item.json.rejection_status;
const rejection_message = !signatureValid ? 'Invalid or missing signature' : item.json.rejection_message;
return [{ json: { ...item.json, is_valid_missed, rejection_status, rejection_message }, binary: item.binary }];'''

IDEMPOTENCY = r'''const item = $input.first();
const tenantId = item.json.tenant_id, eventKey = item.json.event_key;
if (typeof tenantId !== 'string' || !tenantId.trim() || typeof eventKey !== 'string' || !eventKey.trim()) throw new Error('Canonical tenant_id and event_key are required for idempotency.');
const idempotency_claim_body = JSON.stringify({ tenant_id: tenantId, event_key: eventKey, event_type: 'call.missed' });
return [{ json: { ...item.json, idempotency_claim_body }, pairedItem: { item: 0 } }];'''

ATTACH_CLAIM = r'''const result = $input.first().json;
const original = $('Prepare Backend Idempotency Claim').item.json;
if (typeof result.claimed !== 'boolean') throw new Error('Backend idempotency claim response is invalid.');
return [{ json: { ...original, is_duplicate: result.claimed !== true }, pairedItem: { item: 0 } }];'''

CHECK_HOURS = r'''const item = $input.first().json;
const policy = item.business_hours;
let is_after_hours = true;
try {
  if (policy && typeof policy.timezone === 'string' && Array.isArray(policy.weekdays) && policy.weekdays.length && typeof policy.start_local === 'string' && typeof policy.end_local === 'string') {
    const [sh, sm] = policy.start_local.split(':').map(Number), [eh, em] = policy.end_local.split(':').map(Number);
    if ([sh, sm, eh, em].every(Number.isInteger) && sh >= 0 && sh < 24 && eh >= 0 && eh < 24 && sm >= 0 && sm < 60 && em >= 0 && em < 60) {
      const parts = new Intl.DateTimeFormat('en-US', { timeZone: policy.timezone, hour12: false, weekday: 'short', hour: '2-digit', minute: '2-digit' }).formatToParts(new Date());
      const f = Object.fromEntries(parts.map(p => [p.type, p.value]));
      const day = { Sun: 6, Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5 }[f.weekday];
      const now = Number(f.hour) * 60 + Number(f.minute), start = sh * 60 + sm, end = eh * 60 + em;
      is_after_hours = !policy.weekdays.includes(day) || now < start || now >= end;
    }
  }
} catch (_) { is_after_hours = true; }
return [{ json: { ...item, is_after_hours } }];'''

BUILD_TEXT = r'''const item = $input.first().json;
const caller = typeof item.caller_number === 'string' ? item.caller_number.trim() : '';
const sender = typeof item.sms_sender_number === 'string' ? item.sms_sender_number.trim() : '';
const owner = typeof item.alert_email === 'string' ? item.alert_email.trim() : '';
const e164 = /^\+[1-9]\d{7,14}$/;
const sms_configuration_valid = e164.test(caller) && e164.test(sender);
const owner_alert_email_valid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(owner);
const name = item.business_name || 'our team';
const booking = item.booking_url ? ' You can book here: ' + item.booking_url : '';
const first = (item.caller_name || '').trim().split(/\s+/)[0];
const greeting = first && !['Unknown', 'Anonymous', 'Unavailable'].includes(first) ? 'Hi ' + first : 'Hi';
const sms_text = sms_configuration_valid ? (item.is_after_hours ? greeting + ', this is ' + name + '. Sorry we missed your call — we are currently closed.' + booking + ' Reply STOP to opt out.' : greeting + ', this is ' + name + '. Sorry we missed your call.' + booking + ' Reply here and we will get back to you. Reply STOP to opt out.') : null;
return [{ json: { ...item, business_sms_number: sms_configuration_valid ? sender : '', business_alert_email: owner_alert_email_valid ? owner : '', sms_configuration_valid, owner_alert_email_valid, sms_text } }];'''

SMS_INTERCEPT = "return $input.all().map(item => ({ json: { ...item.json, sid: '', sms_delivery_intercepted: true, sms_delivery_status: 'intercepted_no_delivery' }, binary: item.binary }));"
EMAIL_INTERCEPT = "return $input.all().map(item => ({ json: { ...item.json, owner_email_intercepted: true, owner_email_delivery_status: 'intercepted_no_delivery' }, binary: item.binary }));"


def connection(target: str, index: int = 0) -> dict:
    return {"node": target, "type": "main", "index": index}


def workflow(name: str, nodes: list[dict], connections: dict) -> dict:
    return {"name": name, "nodes": nodes, "connections": connections, "active": False,
            "settings": {"executionOrder": "v1", "binaryMode": "separate"},
            "versionId": str(uuid.uuid4()), "meta": {"templateCredsSetupCompleted": False}, "tags": []}


def gateway() -> dict:
    webhook = node("Local VoxoraOS Event Receiver", "webhook", 0, 0,
                   {"httpMethod": "POST", "path": "voxoraos/events", "responseMode": "responseNode",
                    "options": {"rawBody": True, "binaryPropertyName": "data"}}, typeVersion=2.1,
                   webhookId=str(uuid.uuid4()), notes="Local-only signed event ingress. Only call.missed is forwarded to the local intercepted Rescue copy.")
    verify = code("Verify HMAC and canonical call.missed envelope", 240, 0, VERIFY_EVENT)
    crypto = hmac_node("Calculate Raw Body HMAC", 480, 0, binary=True, property_name="hmacDigest")
    compare = code("Compare HMAC and event validation", 720, 0, COMPARE_GATEWAY_HMAC)
    accepted = if_node("Signature and event valid?", 960, 0,
                       [boolean_condition("valid", "={{ $json.signatureValid && $json.envelopeValid && $json.missedCallValid }}")])
    forward = node("Forward signed raw event to local Rescue", "httpRequest", 1200, -80,
                   {"method": "POST", "url": "http://127.0.0.1:5678/webhook/voxoraos/missed-call-rescue-local",
                    "sendHeaders": True, "headerParameters": {"parameters": [
                        {"name": "Content-Type", "value": "application/json"},
                        {"name": "X-Voxora-Signature", "value": "={{ $json.signature }}"}]},
                    "sendBody": True, "contentType": "binaryData", "inputDataFieldName": "data",
                    "options": {"response": {"responseFormat": "json"}}}, typeVersion=4.2,
                   onError="continueErrorOutput", notes="Same n8n container loopback; sends the original signed bytes, not reserialized JSON.")
    accepted_response = respond("Accept delivered call.missed", 1440, -80, {"accepted": True, "event_type": "call.missed"}, 202)
    reject = respond("Reject invalid signature or event", 1200, 160,
                     "={{ { accepted: false, error: $json.error } }}", "={{ $json.responseCode }}")
    delivery_error = respond("Reject local Rescue delivery failure", 1440, 80,
                              {"accepted": False, "error": "Local Rescue delivery failed"}, 502)
    con = {
        webhook["name"]: {"main": [[connection(verify["name"])] ]},
        verify["name"]: {"main": [[connection(crypto["name"])] ]},
        crypto["name"]: {"main": [[connection(compare["name"])] ]},
        compare["name"]: {"main": [[connection(accepted["name"])] ]},
        accepted["name"]: {"main": [[connection(forward["name"])], [connection(reject["name"])] ]},
        forward["name"]: {"main": [[connection(accepted_response["name"])], [connection(delivery_error["name"])] ]},
    }
    return workflow("LOCAL TEST - VoxoraOS Central Gateway", [webhook, verify, crypto, compare, accepted, forward, accepted_response, reject, delivery_error], con)


def rescue() -> dict:
    webhook = node("Receive Call Event", "webhook", 0, 0,
                   {"httpMethod": "POST", "path": "voxoraos/missed-call-rescue-local", "responseMode": "responseNode",
                    "options": {"rawBody": True, "binaryPropertyName": "data"}}, typeVersion=2.1,
                   webhookId=str(uuid.uuid4()), notes="Local-only webhook. No production workflow is changed or activated.")
    normalize = code("Normalize Call Event", 240, 0, RESCUE_NORMALIZE)
    verify_crypto = hmac_node("Verify Backend Signature", 480, 0, binary=True, property_name="hmacDigest")
    compare = code("Compare Backend HMAC", 720, 0, COMPARE_RESCUE_HMAC)
    valid = if_node("Is This a Valid Missed Call?", 960, 0,
                    [boolean_condition("valid", "={{ $json.is_valid_missed }}")])
    prepare = code("Prepare Backend Idempotency Claim", 1200, -80, IDEMPOTENCY)
    sign_claim = hmac_node("Calculate Backend Idempotency HMAC", 1440, -80, binary=False,
                           property_name="idempotency_claim_signature", value="={{ $json.idempotency_claim_body }}")
    claim = node("Claim Idempotency in Local Backend", "httpRequest", 1680, -80,
                 {"method": "POST", "url": "http://127.0.0.1:8001/api/workflows/inbound/missed-call-idempotency/claim",
                  "sendHeaders": True, "headerParameters": {"parameters": [
                      {"name": "Content-Type", "value": "application/json"},
                      {"name": "X-Voxora-Signature", "value": "={{ 'sha256=' + $json.idempotency_claim_signature }}"}]},
                  "sendBody": True, "contentType": "raw", "rawContentType": "application/json",
                  "body": "={{ $json.idempotency_claim_body }}", "options": {"response": {"responseFormat": "json"}}},
                 typeVersion=4.2, notes="Local-only development idempotency endpoint on loopback port 8001.")
    attach = code("Attach Idempotency Result", 1920, -80, ATTACH_CLAIM)
    new_event = if_node("Is This a New Call Event?", 2160, -80,
                        [boolean_condition("new", "={{ $json.is_duplicate }}", False)])
    hours = code("Check Business Hours", 2400, -160, CHECK_HOURS)
    build = code("Build Missed-Call Text", 2640, -160, BUILD_TEXT)
    gate = if_node("SMS Consent and Hours Allowed?", 2880, -160, [
        boolean_condition("recovery_enabled", "={{ $json.recovery_enabled }}"),
        boolean_condition("sms_consent", "={{ $json.sms_consent }}"),
        boolean_condition("not_dnc", "={{ $json.do_not_call }}", False),
        boolean_condition("within_hours", "={{ $json.is_after_hours }}", False),
        boolean_condition("sms_config", "={{ $json.sms_configuration_valid }}"),
    ])
    sms = code("Mock SMS Interception (No Provider Call)", 3120, -240, SMS_INTERCEPT,
               notes="Always intercepts. No Twilio node or credential exists in this workflow.")
    owner_gate = if_node("Owner Alert Email Configured?", 3360, -80,
                         [boolean_condition("email_valid", "={{ $('Build Missed-Call Text').item.json.owner_alert_email_valid }}")])
    email = code("Mock Owner Email Interception", 3600, -160, EMAIL_INTERCEPT,
                 notes="Always intercepts. No Gmail/SMTP node or credential exists in this workflow.")
    finish = respond("Respond Event Accepted", 3840, -80, {"accepted": True, "test_mode": True}, 202)
    duplicate = respond("Respond Duplicate Suppressed", 2400, 40, {"accepted": True, "duplicate": True}, 202)
    invalid = respond("Reject Invalid Event", 1200, 160,
                      "={{ { accepted: false, error: $json.rejection_message } }}", "={{ $json.rejection_status }}")
    email_missing = respond("Skip Missing Owner Email", 3600, 80,
                            {"accepted": True, "owner_notification": "skipped_missing_email"}, 202)
    con = {
        webhook["name"]: {"main": [[connection(normalize["name"])] ]},
        normalize["name"]: {"main": [[connection(verify_crypto["name"])] ]},
        verify_crypto["name"]: {"main": [[connection(compare["name"])] ]},
        compare["name"]: {"main": [[connection(valid["name"])] ]},
        valid["name"]: {"main": [[connection(prepare["name"])], [connection(invalid["name"])] ]},
        prepare["name"]: {"main": [[connection(sign_claim["name"])] ]},
        sign_claim["name"]: {"main": [[connection(claim["name"])] ]},
        claim["name"]: {"main": [[connection(attach["name"])] ]},
        attach["name"]: {"main": [[connection(new_event["name"])] ]},
        new_event["name"]: {"main": [[connection(hours["name"])], [connection(duplicate["name"])] ]},
        hours["name"]: {"main": [[connection(build["name"])] ]},
        build["name"]: {"main": [[connection(gate["name"])] ]},
        gate["name"]: {"main": [[connection(sms["name"])], [connection(owner_gate["name"])] ]},
        sms["name"]: {"main": [[connection(owner_gate["name"])] ]},
        owner_gate["name"]: {"main": [[connection(email["name"])], [connection(email_missing["name"])] ]},
        email["name"]: {"main": [[connection(finish["name"])] ]},
    }
    return workflow("LOCAL TEST - Missed Call Rescue (Intercepted)",
                    [webhook, normalize, verify_crypto, compare, valid, prepare, sign_claim, claim, attach, new_event, hours, build, gate, sms, owner_gate, email, finish, duplicate, invalid, email_missing], con)


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for filename, data in (
        ("voxoraos-central-gateway.local.json", gateway()),
        ("missed-call-rescue-intercepted.local.json", rescue()),
    ):
        path = OUTPUT / filename
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {path.relative_to(ROOT)} (inactive; {len(data['nodes'])} nodes).")


if __name__ == "__main__":
    main()
