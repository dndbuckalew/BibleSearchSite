# backend/platform/integrations/hubspot/hubspot_service.py

import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from dotenv import load_dotenv


env_path = Path(__file__).resolve().parents[3] / ".env"
load_dotenv(env_path)


class HubSpotService:
    def __init__(self) -> None:
        self.access_token = os.getenv("HUBSPOT_ACCESS_TOKEN")

        self.base_url = "https://api.hubapi.com"

    def create_contact(self, audience_record: dict[str, Any]) -> dict[str, Any]:
        if not self.access_token:
            raise ValueError("HUBSPOT_ACCESS_TOKEN is not configured.")

        url = f"{self.base_url}/crm/v3/objects/contacts"

        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }

        payload = {
            "properties": {
                "firstname": audience_record.get("first_name"),
                "lastname": audience_record.get("last_name"),
                "email": audience_record.get("email"),
                "contact_type": audience_record.get("contact_type"),

                # AI-EP-001
                "company": audience_record.get("organization"),

                "city": audience_record.get("city"),
                "state": audience_record.get("state"),

                "consent": audience_record.get("consent"),
                "hcgo_domain": audience_record.get("hcgo_domain"),

                "source": audience_record.get("source"),
                "submitted_at": audience_record.get("submitted_at"),
            }
        }

        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=10,
        )

        if response.status_code == 409:
            return {
                "status": "existing_contact",
                "message": (
                    "This email address is already connected with "
                    "Bible Therapy Assistantâ„¢. Each email address "
                    "can only be associated with one contact. "
                    "Would you like to update the information "
                    "associated with this email address?"
                ),
            }

        if not response.ok:
            response.raise_for_status()

        return response.json()

    def read_verified_account_profile(self, *, email: str, account_id: str) -> dict[str, Any]:
        """Read only editable profile fields for an authenticated BTA identity."""
        if not self.access_token:
            raise ValueError("HUBSPOT_ACCESS_TOKEN is not configured.")

        collection = f"{self.base_url}/crm/v3/objects/contacts"
        headers = {"Authorization": f"Bearer {self.access_token}"}
        account_property = "bta_account_id"
        editable_fields = {
            "firstname": "firstName",
            "lastname": "lastName",
            "contact_type": "contactType",
            "company": "organization",
            "city": "city",
            "state": "state",
        }
        fields = ",".join(("email", account_property, "consent", *editable_fields))

        def lookup(identifier: str, property_name: str):
            return requests.get(
                f"{collection}/{quote(identifier, safe='')}",
                headers=headers,
                params={"properties": fields, "idProperty": property_name},
                timeout=10,
            )

        response = lookup(account_id, account_property)
        if response.status_code == 404:
            response = lookup(email, "email")
        if response.status_code == 404:
            return {"email": email}

        response.raise_for_status()
        properties = response.json()["properties"]
        contact_email = properties.get("email") or ""
        linked_account_id = properties.get(account_property)
        if contact_email.casefold() != email.casefold() or (
            linked_account_id and linked_account_id != account_id
        ):
            raise ValueError("HubSpot contact does not match the verified BTA account.")

        return {
            "email": email,
            **{name: properties.get(prop) or "" for prop, name in editable_fields.items()},
            "consent": str(properties.get("consent")).casefold() in {"true", "yes"},
        }

    def link_verified_account(
        self, *, email: str, account_id: str, signup_store_value: str
    ) -> str:
        """Link a verified account using the store option's HubSpot internal value."""
        if not self.access_token:
            raise ValueError("HUBSPOT_ACCESS_TOKEN is not configured.")

        collection = f"{self.base_url}/crm/v3/objects/contacts"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        account_property = "bta_account_id"
        store_property = "bta_original_signup_store"
        fields = {"properties": f"{account_property},{store_property}"}
        existing_account = requests.get(
            f"{collection}/{quote(account_id, safe='')}",
            headers=headers,
            params={**fields, "idProperty": account_property},
            timeout=10,
        )
        if existing_account.status_code != 404:
            existing_account.raise_for_status()
            return str(existing_account.json()["id"])

        email_url = f"{collection}/{quote(email, safe='')}"
        existing_contact = requests.get(
            email_url,
            headers=headers,
            params={**fields, "idProperty": "email"},
            timeout=10,
        )
        if existing_contact.status_code == 404:
            created = requests.post(
                collection,
                headers=headers,
                json={"properties": {
                    "email": email,
                    account_property: account_id,
                    store_property: signup_store_value,
                }},
                timeout=10,
            )
            # A concurrent signup or an ambiguous write can yield a conflict.
            # Let the caller retry from the identity lookup.
            created.raise_for_status()
            return str(created.json()["id"])

        existing_contact.raise_for_status()
        contact = existing_contact.json()
        current = contact["properties"]
        linked_account = current.get(account_property)
        if linked_account and linked_account != account_id:
            raise ValueError("HubSpot contact is linked to a different BTA account.")

        updates = {account_property: account_id}
        if not current.get(store_property):
            updates[store_property] = signup_store_value
        contact_id = str(contact["id"])
        updated = requests.patch(
            f"{collection}/{quote(contact_id, safe='')}",
            headers=headers,
            json={"properties": updates},
            timeout=10,
        )
        updated.raise_for_status()
        return contact_id

    def update_linked_contact(self, *, account_id: str, properties: dict[str, str]) -> None:
        """Update only BTA-owned fields on the contact linked to this account."""
        if not self.access_token:
            raise ValueError("HUBSPOT_ACCESS_TOKEN is not configured.")
        if not properties or not properties.keys() <= {"firstname", "lastname", "bta_account_status"}:
            raise ValueError("Unsupported BTA contact fields.")
        collection = f"{self.base_url}/crm/v3/objects/contacts"
        headers = {"Authorization": f"Bearer {self.access_token}"}
        contact = requests.get(
            f"{collection}/{quote(account_id, safe='')}",
            params={"idProperty": "bta_account_id", "properties": "bta_account_id"},
            headers=headers,
            timeout=10,
        )
        contact.raise_for_status()
        record = contact.json()
        if record["properties"].get("bta_account_id") != account_id:
            raise ValueError("HubSpot returned a different BTA account.")
        contact_id = quote(str(record["id"]), safe="")
        response = requests.patch(
            f"{collection}/{contact_id}", headers=headers,
            json={"properties": properties}, timeout=10,
        )
        response.raise_for_status()
