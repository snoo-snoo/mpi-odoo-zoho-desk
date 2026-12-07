# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

from lxml import etree

from odoo.tests import TransactionCase, new_test_user, tagged

_HIDDEN_FIELDS = ("invoice_ids", "invoices_count", "picking_ids", "pickings_count")


@tagged("post_install", "-at_install")
class TestHelpdeskTicketFormGroups(TransactionCase):
    def test_helpdesk_manager_form_omits_invoice_and_picking_fields(self):
        self.env["ir.ui.view"]._mpi_zoho_restrict_ticket_cross_app_fields()
        user = new_test_user(
            self.env,
            login="mpi_zoho_helpdesk_only",
            groups="base.group_user,helpdesk.group_helpdesk_manager",
        )
        for xmlid in (
            "account.group_account_invoice",
            "account.group_account_readonly",
            "stock.group_stock_user",
        ):
            if self.env.ref(xmlid, raise_if_not_found=False):
                self.assertFalse(user.has_group(xmlid))
        names = _form_field_names(self.env["helpdesk.ticket"].with_user(user))
        for field_name in _HIDDEN_FIELDS:
            self.assertNotIn(field_name, names)
        admin_names = _form_field_names(self.env["helpdesk.ticket"])
        if admin_names.intersection(_HIDDEN_FIELDS):
            view = self.env.ref(
                "mpi_helpdesk_zoho.view_helpdesk_ticket_form_cross_app_groups"
            )
            spec = etree.fromstring(view.arch)
            if "picking_ids" in admin_names:
                self.assertIn("stock.group_stock_user", _groups_on(spec, "picking_ids"))
            for field_name in ("invoice_ids", "invoices_count"):
                if field_name in admin_names:
                    groups = _groups_on(spec, field_name)
                    self.assertIn("account.group_account_invoice", groups)
                    self.assertIn("account.group_account_readonly", groups)


def _form_field_names(ticket_model):
    arch = ticket_model.get_view(view_type="form")["arch"]
    root = etree.fromstring(arch)
    return {node.get("name") for node in root.xpath("//field[@name]")}


def _groups_on(spec, field_name):
    nodes = spec.xpath(
        "//field[@name='%s']/attribute[@name='groups']" % field_name
    )
    return nodes[0].text or "" if nodes else ""
