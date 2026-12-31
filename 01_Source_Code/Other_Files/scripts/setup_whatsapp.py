"""Prepare a WhatsApp Business Account: connect the app and create the message templates.

Reads WHATSAPP_ACCESS_TOKEN and WHATSAPP_BUSINESS_ACCOUNT_ID from Backend/.env. Running it again
is safe: a template that already exists is left as it is. Run from Backend/:

    .venv/bin/python ../Other_Files/scripts/setup_whatsapp.py --dry-run   # only print the templates
    .venv/bin/python ../Other_Files/scripts/setup_whatsapp.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import httpx

BACKEND_DIR = Path(__file__).resolve().parents[2] / "Backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.channels.whatsapp.templates import (  # noqa: E402
    APPROVED_WHATSAPP_TEMPLATES,
    SIGN_IN_CODE_TEMPLATE,
)
from app.core.config import Settings, get_settings  # noqa: E402
from app.models.enums import Language  # noqa: E402

# {{1}} is the complaint number and {{2}} the status. Meta rejects a text that starts or ends
# with a variable.
BODIES: dict[str, dict[Language, str]] = {
    "grievance_registered": {
        Language.EN: "Your complaint {{1}} is registered. Status: {{2}}. Please keep the number.",
        Language.HI: "आपकी शिकायत {{1}} दर्ज हो गई है। स्थिति: {{2}}। कृपया यह नंबर संभालकर रखें।",
        Language.MR: "तुमची तक्रार {{1}} नोंदवली आहे. स्थिती: {{2}}. कृपया हा क्रमांक जपून ठेवा.",
    },
    "grievance_status_update": {
        Language.EN: "There is news on your complaint {{1}}. Status: {{2}}. Send /status for more.",
        Language.HI: "आपकी शिकायत {{1}} पर नई जानकारी है। स्थिति: {{2}}। अधिक के लिए /status भेजें।",
        Language.MR: "तुमच्या तक्रारी {{1}} बद्दल नवी माहिती आहे. स्थिती: {{2}}. अधिकसाठी /status पाठवा.",
    },
    "grievance_clarification_request": {
        Language.EN: "The officer needs more details on complaint {{1}}. Status: {{2}}. "
        "Please answer on the TakrarSetu website.",
        Language.HI: "अधिकारी को शिकायत {{1}} पर और जानकारी चाहिए। स्थिति: {{2}}। "
        "कृपया TakrarSetu वेबसाइट पर जवाब दें।",
        Language.MR: "अधिकाऱ्यांना तक्रार {{1}} बद्दल अधिक माहिती हवी आहे. स्थिती: {{2}}. "
        "कृपया TakrarSetu वेबसाइटवर उत्तर द्या.",
    },
    "grievance_resolution_notice": {
        Language.EN: "There is an update on the solution for complaint {{1}}. Status: {{2}}. "
        "Please check it on the TakrarSetu website.",
        Language.HI: "शिकायत {{1}} के समाधान पर नई जानकारी है। स्थिति: {{2}}। "
        "कृपया TakrarSetu वेबसाइट पर देखें।",
        Language.MR: "तक्रार {{1}} च्या निराकरणाबद्दल नवी माहिती आहे. स्थिती: {{2}}. "
        "कृपया TakrarSetu वेबसाइटवर पहा.",
    },
}


def build_templates(settings: Settings) -> list[dict[str, Any]]:
    """Return one request per template and language."""
    minutes = min(max(settings.citizen_challenge_ttl_seconds // 60, 1), 90)
    requests: list[dict[str, Any]] = []
    for name, codes in APPROVED_WHATSAPP_TEMPLATES.items():
        for language, code in codes.items():
            if name == SIGN_IN_CODE_TEMPLATE:
                # Meta writes the text of these itself.
                category = "AUTHENTICATION"
                components: list[dict[str, Any]] = [
                    {"type": "BODY", "add_security_recommendation": True},
                    {"type": "FOOTER", "code_expiration_minutes": minutes},
                    {"type": "BUTTONS", "buttons": [{"type": "OTP", "otp_type": "COPY_CODE"}]},
                ]
            else:
                category = "UTILITY"
                example = {"body_text": [["HF-2026-2345678A", "Under review"]]}
                components = [{"type": "BODY", "text": BODIES[name][language], "example": example}]
            requests.append(
                {"name": name, "language": code, "category": category, "components": components}
            )
    return requests


def _error_text(response: httpx.Response) -> str:
    try:
        error = response.json()["error"]
        return str(error.get("error_user_msg") or error["message"])
    except (ValueError, KeyError):
        return f"HTTP {response.status_code}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Print the templates only.")
    dry_run = parser.parse_args().dry_run
    settings = get_settings()
    templates = build_templates(settings)
    if dry_run:
        print(json.dumps(templates, indent=2, ensure_ascii=False))
        return 0
    if settings.whatsapp_access_token is None or not settings.whatsapp_business_account_id:
        print("Set WHATSAPP_ACCESS_TOKEN and WHATSAPP_BUSINESS_ACCOUNT_ID in Backend/.env.")
        return 1

    base = settings.whatsapp_api_base_url.rstrip("/")
    account = f"{base}/{settings.whatsapp_api_version}/{settings.whatsapp_business_account_id}"
    token = settings.whatsapp_access_token.get_secret_value().strip()
    failed = 0
    with httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=30) as client:
        listing = client.get(
            f"{account}/message_templates", params={"fields": "name,language,status", "limit": 200}
        )
        if not listing.is_success:
            print(f"FAILED  read the account: {_error_text(listing)}")
            return 1
        existing = {(t["name"], t["language"]): t["status"] for t in listing.json()["data"]}
        steps = [("connect the app to the account", "subscribed_apps", None)] + [
            (f"{t['name']} ({t['language']})", "message_templates", t) for t in templates
        ]
        for label, path, body in steps:
            if body and (body["name"], body["language"]) in existing:
                print(f"EXISTS  {label}: {existing[body['name'], body['language']]}")
                continue
            response = client.post(f"{account}/{path}", json=body)
            if response.is_success:
                print(f"OK      {label}: {response.json().get('status', 'done')}")
                continue
            failed += 1
            print(f"FAILED  {label}: {_error_text(response)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
