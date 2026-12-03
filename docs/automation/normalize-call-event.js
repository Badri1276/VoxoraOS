// Source copy for the n8n Code node "Normalize Call Event".
const request = $input.first();
const raw = request.json.body;
const envelope =
  raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
const data =
  envelope.data && typeof envelope.data === 'object' && !Array.isArray(envelope.data)
    ? envelope.data
    : {};

const keys = [
  'schema_version',
  'event_id',
  'event_key',
  'tenant_id',
  'event_type',
  'occurred_at',
  'source',
];

const envelopeValid =
  keys.every(
    (key) =>
      typeof envelope[key] === 'string' && envelope[key].trim().length > 0,
  ) &&
  envelope.schema_version === '1.0' &&
  !Number.isNaN(Date.parse(envelope.occurred_at)) &&
  envelope.data !== null &&
  typeof envelope.data === 'object' &&
  !Array.isArray(envelope.data);

const supported = envelope.event_type === 'call.missed';
const phone = typeof data.phone === 'string' ? data.phone.trim() : '';

const identifiersValid =
  typeof data.call_id === 'string' &&
  data.call_id.trim().length > 0 &&
  Number.isInteger(data.employee_id) &&
  data.employee_id > 0 &&
  data.tenant_id === envelope.tenant_id &&
  data.status === 'missed' &&
  /^\+[1-9]\d{7,14}$/.test(phone);

const isValidMissed = envelopeValid && supported && identifiersValid;

const rejectionStatus = isValidMissed
  ? null
  : !envelopeValid
    ? 400
    : 422;

const rejectionMessage = !envelopeValid
  ? 'Malformed canonical event envelope'
  : !supported
    ? 'Unsupported event type'
    : !identifiersValid
      ? 'Missing or mismatched missed-call identifiers'
      : null;

return [
  {
    json: {
      event_id: envelope.event_id || '',
      event_key: envelope.event_key || '',
      tenant_id: envelope.tenant_id || '',
      event_type: envelope.event_type || '',
      caller_number: phone,
      caller_name: data.customer_name || 'Unknown Caller',
      business_number: '',
      call_status: data.status || 'unknown',
      source: envelope.source || 'unknown',
      timestamp: envelope.occurred_at || '',
      sms_consent: data.sms_consent === true,
      callback_consent: data.callback_consent === true,
      do_not_call: data.do_not_call === true,
      recovery_enabled: data.recovery_enabled === true,
      business_hours: data.business_hours || null,
      business_name: data.business_name || '',
      sms_sender_number: data.sms_sender_number || '',
      alert_email: data.alert_email || '',
      booking_url: data.booking_url || '',
      is_valid_missed: isValidMissed,
      rejection_status: rejectionStatus,
      rejection_message: rejectionMessage,
    },
    binary: request.binary,
  },
];
