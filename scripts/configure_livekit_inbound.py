"""Create a LiveKit inbound SIP trunk and per-call dispatch rule.

Run with the LiveKit Python SDK installed (the worker's venv has the pinned SDK).
Default mode validates and prints a redacted plan. Pass --apply to create resources.
Configuration and credentials are supplied through VOXORA_LIVEKIT_INBOUND_CONFIG;
this script never prints their values.
"""

from __future__ import annotations

import argparse
import asyncio
import ipaddress
import json
import os
import re
import sys

from livekit import api


E164 = re.compile(r"^\+[1-9]\d{7,14}$")
TENANT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,79}$")


def load_config() -> dict:
    raw = os.getenv("VOXORA_LIVEKIT_INBOUND_CONFIG", "").strip()
    if not raw:
        raise ValueError("VOXORA_LIVEKIT_INBOUND_CONFIG is required")
    config = json.loads(raw)
    if not isinstance(config, dict):
        raise ValueError("Inbound config must be a JSON object")
    required = ("tenant_id", "employee_id", "business_number", "trunk_name", "allowed_addresses")
    if any(key not in config for key in required):
        raise ValueError("Inbound config is missing a required routing field")
    if not isinstance(config["tenant_id"], str) or not TENANT_ID.fullmatch(config["tenant_id"]):
        raise ValueError("tenant_id must be a valid tenant identifier")
    if isinstance(config["employee_id"], bool) or not isinstance(config["employee_id"], int) or config["employee_id"] <= 0:
        raise ValueError("employee_id must be a positive integer")
    if not isinstance(config["business_number"], str) or not E164.fullmatch(config["business_number"]):
        raise ValueError("business_number must be E.164")
    if not isinstance(config["trunk_name"], str) or not config["trunk_name"].strip():
        raise ValueError("trunk_name must be non-empty")
    addresses = config["allowed_addresses"]
    if not isinstance(addresses, list) or not addresses:
        raise ValueError("Twilio Elastic SIP requires provider source IP addresses in allowed_addresses")
    try:
        for address in addresses:
            ipaddress.ip_network(address, strict=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("allowed_addresses must contain valid IP addresses or CIDR ranges") from exc
    if config.get("auth_username") or config.get("auth_password"):
        raise ValueError("Twilio Elastic SIP inbound uses IP allowlisting, not LiveKit username/password auth")
    return config


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Create the trunk and dispatch rule")
    args = parser.parse_args()
    try:
        config = load_config()
        url = os.getenv("LIVEKIT_URL", "").strip()
        key = os.getenv("LIVEKIT_API_KEY", "").strip()
        secret = os.getenv("LIVEKIT_API_SECRET", "").strip()
        deployment = os.getenv("LIVEKIT_AGENT_DEPLOYMENT", "").strip()
        if args.apply and not (url and key and secret):
            raise ValueError("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET are required with --apply")
        if not deployment:
            raise ValueError("LIVEKIT_AGENT_DEPLOYMENT must name the intended worker deployment")
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    agent_name = os.getenv("LIVEKIT_AGENT_NAME", "voxora-employee")
    print("Validated inbound configuration:")
    print(f"  trunk name: {config['trunk_name']}")
    print(f"  business number: {config['business_number']}")
    print(f"  tenant: {config['tenant_id']}; employee: {config['employee_id']}")
    print(f"  agent: {agent_name}; deployment: {deployment or '(any)'}")
    print("  rooms: individual per-call; caller number visible")
    if not args.apply:
        print("Dry run only. Pass --apply to create LiveKit resources.")
        return 0

    metadata = json.dumps({
        "direction": "inbound_sip",
        "tenant_id": config["tenant_id"],
        "employee_id": config["employee_id"],
        "business_number": config["business_number"],
    }, separators=(",", ":"))
    async with api.LiveKitAPI(url, key, secret) as lk:
        trunks = await lk.sip.list_sip_inbound_trunk(
            api.ListSIPInboundTrunkRequest(numbers=[config["business_number"]])
        )
        matching_trunks = [t for t in trunks.items if config["business_number"] in t.numbers]
        if len(matching_trunks) > 1:
            raise RuntimeError("Multiple LiveKit inbound trunks already use this number; resolve manually")
        if matching_trunks:
            trunk = matching_trunks[0]
            if trunk.name != config["trunk_name"] or set(trunk.allowed_addresses) != set(config["allowed_addresses"]):
                raise RuntimeError("A LiveKit trunk exists for this number with different settings; refusing to duplicate or overwrite it")
            created_trunk = False
        else:
            trunk = None
            created_trunk = False

        room_agent = {"agent_name": agent_name, "metadata": metadata}
        if deployment:
            room_agent["deployment"] = deployment
        request_fields = dict(
            name=f"{config['trunk_name']} inbound dispatch",
            inbound_numbers=[config["business_number"]],
            hide_phone_number=False,
            rule=api.SIPDispatchRule(
                dispatch_rule_individual=api.SIPDispatchRuleIndividual(
                    room_prefix="voxora-inbound-"
                )
            ),
            room_config=api.RoomConfiguration(agents=[room_agent]),
        )
        rules = await lk.sip.list_sip_dispatch_rule(api.ListSIPDispatchRuleRequest())
        same_number = [r for r in rules.items if config["business_number"] in r.inbound_numbers]
        if same_number:
            if trunk is None:
                raise RuntimeError("A dispatch rule already uses this number but no matching trunk exists; refusing to create duplicates")
            request = api.CreateSIPDispatchRuleRequest(trunk_ids=[trunk.sip_trunk_id], **request_fields)
            exact = [r for r in same_number if trunk.sip_trunk_id in r.trunk_ids]
            if len(exact) != 1 or len(same_number) != 1:
                raise RuntimeError("A dispatch rule already routes this number differently; refusing to duplicate or overwrite it")
            existing = exact[0]
            if existing.hide_phone_number or existing.room_config != request.room_config or existing.rule != request.rule:
                raise RuntimeError("An existing dispatch rule for this number has different settings; refusing to overwrite it")
            dispatch = existing
            created_dispatch = False
        else:
            if trunk is None:
                trunk_info = api.SIPInboundTrunkInfo(
                    name=config["trunk_name"],
                    numbers=[config["business_number"]],
                    allowed_addresses=config["allowed_addresses"],
                )
                trunk = await lk.sip.create_sip_inbound_trunk(
                    api.CreateSIPInboundTrunkRequest(trunk=trunk_info)
                )
                created_trunk = True
            request = api.CreateSIPDispatchRuleRequest(trunk_ids=[trunk.sip_trunk_id], **request_fields)
            dispatch = await lk.sip.create_sip_dispatch_rule(request)
            created_dispatch = True
    state = "Created" if created_trunk else "Reused existing"
    print(f"{state} inbound trunk; {'created' if created_dispatch else 'reused existing'} dispatch rule.")
    print(f"  trunk id: {trunk.sip_trunk_id}")
    print(f"  dispatch id: {dispatch.sip_dispatch_rule_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
