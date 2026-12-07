# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

from unittest.mock import MagicMock, patch

from odoo.exceptions import UserError

from odoo.addons.mpi_helpdesk_zoho.lib.desk_client import DeskClientError
from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import mute_logger

try:
    from psycopg2 import IntegrityError
except ImportError:
    from psycopg.errors import UniqueViolation as IntegrityError


@tagged("post_install", "-at_install")
class TestConnection(TransactionCase):
    def test_one_connection_per_company(self):
        Connection = self.env["mpi.zoho.desk.connection"]
        Connection.create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
            }
        )
        with mute_logger("odoo.sql_db"), self.assertRaises(IntegrityError):
            with self.env.cr.savepoint():
                Connection.create(
                    {
                        "name": "Desk EU 2",
                        "desk_org_id": "2",
                        "company_id": self.env.company.id,
                    }
                )

    def test_mapped_team_queues_create_once_per_request(self):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "state": "verified",
            }
        )
        team = self.env["helpdesk.team"].search([], limit=1)
        if not team:
            team = self.env["helpdesk.team"].create({"name": "Support"})
        self.env["mpi.zoho.desk.team.map"].create(
            {"connection_id": connection.id, "team_id": team.id}
        )
        ticket = self.env["helpdesk.ticket"].create(
            {
                "name": "Boiler leak",
                "team_id": team.id,
                "company_id": self.env.company.id,
            }
        )
        outbox = self.env["mpi.zoho.desk.outbox"].search(
            [("helpdesk_ticket_id", "=", ticket.id), ("event_type", "=", "create_ticket")]
        )
        self.assertEqual(len(outbox), 1)
        self.assertFalse(self.env.cr.precommit.data.get("mpi.zoho.desk.catchup_scheduled"))

    def test_backfill_button_queues_cron_instead_of_inline_sync(self):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "state": "verified",
            }
        )
        self.env["mpi.zoho.desk.department.map"].create(
            {
                "connection_id": connection.id,
                "desk_department_id": "D1",
                "desk_department_name": "Support",
                "sync_inbound": True,
            }
        )
        with patch.object(
            type(connection), "_sync_from_desk", autospec=True
        ) as fake_sync, patch.object(
            type(connection), "_schedule_catchup_once", autospec=True
        ):
            action = connection.action_backfill()
        fake_sync.assert_not_called()
        self.assertIn(connection.id, connection._pending_backfill_connection_ids())
        self.assertEqual(action.get("tag"), "display_notification")

    def test_backfill_requires_department_map(self):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "state": "verified",
            }
        )
        with self.assertRaises(UserError):
            connection.action_backfill()

    def test_unmapped_team_does_not_queue(self):
        self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
            }
        )
        team = self.env["helpdesk.team"].create({"name": "Internal IT"})
        ticket = self.env["helpdesk.ticket"].create(
            {
                "name": "VPN",
                "team_id": team.id,
                "company_id": self.env.company.id,
            }
        )
        outbox = self.env["mpi.zoho.desk.outbox"].search(
            [("helpdesk_ticket_id", "=", ticket.id)]
        )
        self.assertFalse(outbox)

    def test_self_client_code_is_exchanged_for_refresh_token(self):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "client_id": "cid",
                "client_secret": "csecret",
                "authorization_code": "1000.grant",
            }
        )

        class FakeTransport:
            def request(self, method, url, **kwargs):
                return {
                    "status_code": 200,
                    "json": {
                        "access_token": "acc",
                        "refresh_token": "1000.refresh",
                    },
                }

        connection._ensure_refresh_token(transport=FakeTransport())
        self.assertEqual(connection.refresh_token, "1000.refresh")
        self.assertEqual(connection.desk_access_token, "acc")
        self.assertTrue(connection.desk_access_token_expires_at)
        self.assertFalse(connection.authorization_code)

    def test_cached_access_token_skips_oauth_refresh(self):
        from datetime import timedelta

        from odoo import fields

        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "client_id": "cid",
                "client_secret": "csecret",
                "refresh_token": "1000.refresh",
                "desk_access_token": "cached-acc",
                "desk_access_token_expires_at": fields.Datetime.now()
                + timedelta(hours=1),
            }
        )

        class FakeTransport:
            def __init__(self):
                self.urls = []

            def request(self, method, url, **kwargs):
                self.urls.append(url)
                if "oauth/v2/token" in url:
                    raise AssertionError("unexpected token refresh")
                return {"status_code": 200, "json": {"data": []}}

        transport = FakeTransport()
        client = connection._make_client(transport=transport)
        client.list_tickets(**{"from": 1, "limit": 1})
        self.assertTrue(all("oauth/v2/token" not in url for url in transport.urls))

    def test_probe_retries_without_org_on_mismatch(self):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "wrong-org",
                "company_id": self.env.company.id,
            }
        )

        class FakeTransport:
            def __init__(self):
                self.calls = []

            def request(self, method, url, **kwargs):
                self.calls.append(kwargs.get("headers") or {})
                if len(self.calls) == 1:
                    return {
                        "status_code": 403,
                        "json": {
                            "errorCode": "OAUTH_ORG_MISMATCH",
                            "message": "The orgId does not match the token.",
                        },
                    }
                return {"status_code": 200, "json": {"data": []}}

        client = connection._token_client(transport=FakeTransport())
        client._access_token = "acc"
        page = connection._probe_tickets(client)
        self.assertEqual(page.get("data"), [])
        self.assertFalse(client.org_id)

    def _connection_with_webhook(self, webhook_id):
        connection = self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
                "state": "verified",
            }
        )
        connection.write({"webhook_id": webhook_id})
        return connection

    def test_register_webhook_updates_existing_id(self):
        connection = self._connection_with_webhook("desk-webhook-1")
        client = MagicMock()
        client.update_webhook.return_value = {"id": "desk-webhook-1"}
        written = []
        origin = type(connection).write

        def capture(self, vals):
            written.append(dict(vals))
            return origin(self, vals)

        with patch.object(type(connection), "_make_client", return_value=client), patch.object(
            type(connection), "write", capture
        ):
            connection.action_register_webhook()
        client.create_webhook.assert_not_called()
        client.update_webhook.assert_called_once()
        self.assertEqual(client.update_webhook.call_args[0][0], "desk-webhook-1")
        self.assertEqual(connection.webhook_id, "desk-webhook-1")
        self.assertIn("desk-webhook-1", [vals.get("webhook_id") for vals in written])

    def test_register_webhook_keeps_id_when_update_fails(self):
        connection = self._connection_with_webhook("desk-webhook-1")
        client = MagicMock()
        client.update_webhook.side_effect = DeskClientError("desk down")
        with patch.object(type(connection), "_make_client", return_value=client):
            connection.action_register_webhook()
        client.create_webhook.assert_not_called()
        self.assertEqual(connection.webhook_id, "desk-webhook-1")
        self.assertIn("desk down", connection.last_error)

    def test_unregister_webhook_deletes_desk_subscription(self):
        connection = self._connection_with_webhook("desk-webhook-1")
        client = MagicMock()
        with patch.object(type(connection), "_make_client", return_value=client):
            connection.action_unregister_webhook()
        client.delete_webhook.assert_called_once_with("desk-webhook-1")
        self.assertFalse(connection.webhook_id)

    def test_unlink_unregisters_webhook_before_delete(self):
        connection = self._connection_with_webhook("desk-webhook-1")
        client = MagicMock()
        with patch.object(type(connection), "_make_client", return_value=client):
            connection.unlink()
        client.delete_webhook.assert_called_once_with("desk-webhook-1")
        self.assertFalse(connection.exists())


@tagged("post_install", "-at_install")
class TestWebhookHttp(HttpCase):
    def _connection(self):
        return self.env["mpi.zoho.desk.connection"].create(
            {
                "name": "Desk EU",
                "desk_org_id": "1",
                "company_id": self.env.company.id,
            }
        )

    def test_unknown_token_is_404(self):
        response = self.url_open("/mpi_helpdesk_zoho/desk/webhook/not-a-real-token")
        self.assertEqual(response.status_code, 404)

    def test_get_handshake_is_200(self):
        connection = self._connection()
        response = self.url_open("/mpi_helpdesk_zoho/desk/webhook/%s" % connection.webhook_token)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, "ok")

    def test_validation_post_without_jwt_is_200(self):
        connection = self._connection()
        url = "/mpi_helpdesk_zoho/desk/webhook/%s" % connection.webhook_token
        response = self.url_open(
            url,
            data=b"{}",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 200)

    def test_post_without_jwt_and_payload_is_401(self):
        connection = self._connection()
        url = "/mpi_helpdesk_zoho/desk/webhook/%s" % connection.webhook_token
        response = self.url_open(
            url,
            data=b'{"eventType":"Ticket_Update"}',
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(response.status_code, 401)
