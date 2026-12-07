# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

import logging
import re

from lxml import etree

from odoo import api, models

_logger = logging.getLogger(__name__)

_ACCOUNT_GROUPS = "account.group_account_invoice,account.group_account_readonly"
_STOCK_GROUPS = "stock.group_stock_user"
# Integer smart-button fields. Their compute reads the comodel even though
# the field itself is not a relational field.
_COUNT_GROUPS = {
    "invoices_count": _ACCOUNT_GROUPS,
    "invoice_count": _ACCOUNT_GROUPS,
    "pickings_count": _STOCK_GROUPS,
    "replacement_count": _STOCK_GROUPS,
}
_COMODEL_GROUPS = {
    "account.move": _ACCOUNT_GROUPS,
    "stock.picking": _STOCK_GROUPS,
}
_VIEW_XMLID = "mpi_helpdesk_zoho.view_helpdesk_ticket_form_cross_app_groups"
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    @api.model
    def _mpi_zoho_restrict_ticket_cross_app_fields(self):
        """Limit ticket-form fields that read invoices or pickings to their app groups.

        helpdesk_account and helpdesk_stock add those fields without a group, so a
        Helpdesk manager triggers Access Denied on account.move and stock.picking.
        The inheritance is built from the fields that are actually on the form.
        """
        parent = self.env.ref("helpdesk.helpdesk_ticket_view_form", raise_if_not_found=False)
        if not parent:
            return self.browse()
        combined = etree.fromstring(
            parent.with_context(load_all_views=True).get_combined_arch()
        )
        groups_by_field = {}
        ticket_fields = self.env["helpdesk.ticket"]._fields
        for node in combined.xpath("//field[@name]"):
            name = node.get("name")
            if not name or not _NAME_RE.match(name):
                continue
            field = ticket_fields.get(name)
            if field is None:
                continue
            groups = _COUNT_GROUPS.get(name) or _COMODEL_GROUPS.get(field.comodel_name)
            if groups:
                groups_by_field[name] = groups
        button_groups = {}
        unnamed_button_fields = {}
        for name, groups in groups_by_field.items():
            for button in combined.xpath("//button[field[@name='%s']]" % name):
                button_name = button.get("name")
                if button_name and _NAME_RE.match(button_name):
                    button_groups[button_name] = groups
                else:
                    unnamed_button_fields[name] = groups
        arch = _inheritance_arch(groups_by_field, button_groups, unnamed_button_fields)
        view = self.env.ref(_VIEW_XMLID, raise_if_not_found=False)
        if not groups_by_field:
            if view and not _same_arch(view.arch, "<data/>"):
                view.write({"arch": "<data/>"})
                self.env.registry.clear_cache()
            return view or self.browse()
        if view and _same_arch(view.arch, arch):
            return view
        values = {
            "name": "helpdesk.ticket.form.cross.app.groups",
            "model": "helpdesk.ticket",
            "inherit_id": parent.id,
            "mode": "extension",
            "priority": 99,
            "arch": arch,
            "active": True,
        }
        if view:
            view.write(values)
        else:
            view = self.sudo().create(values)
            self.env["ir.model.data"]._update_xmlids(
                [
                    {
                        "xml_id": _VIEW_XMLID,
                        "record": view,
                        "noupdate": False,
                    }
                ]
            )
        self.env.registry.clear_cache()
        return view

    def _register_hook(self):
        result = super()._register_hook()
        try:
            self._mpi_zoho_restrict_ticket_cross_app_fields()
        except Exception:
            _logger.exception(
                "Could not restrict invoice and picking fields on the helpdesk ticket form"
            )
        return result


def _same_arch(stored, generated):
    if not stored or not generated:
        return False
    return etree.tostring(etree.fromstring(stored)) == etree.tostring(etree.fromstring(generated))


def _inheritance_arch(groups_by_field, button_groups, unnamed_button_fields):
    data = etree.Element("data")
    for name, groups in groups_by_field.items():
        _add_groups(data, "field", {"name": name, "position": "attributes"}, groups)
    for name, groups in button_groups.items():
        _add_groups(
            data,
            "xpath",
            {"expr": "//button[@name='%s']" % name, "position": "attributes"},
            groups,
        )
    for name, groups in unnamed_button_fields.items():
        _add_groups(
            data,
            "xpath",
            {"expr": "//button[field[@name='%s']]" % name, "position": "attributes"},
            groups,
        )
    return etree.tostring(data, encoding="unicode")


def _add_groups(parent, tag, attrib, groups):
    spec = etree.SubElement(parent, tag, attrib)
    attribute = etree.SubElement(spec, "attribute", name="groups")
    attribute.text = groups
