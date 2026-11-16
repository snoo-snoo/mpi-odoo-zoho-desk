# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class MpiZohoAgentMap(models.Model):
    _name = "mpi.zoho.desk.agent.map"
    _description = "Agent Map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    desk_agent_id = fields.Char(required=True)
    desk_agent_email = fields.Char()
    user_id = fields.Many2one("res.users", ondelete="cascade")


class MpiZohoStatusMap(models.Model):
    _name = "mpi.zoho.desk.status.map"
    _description = "Status Map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    desk_status = fields.Char(required=True)
    stage_id = fields.Many2one("helpdesk.stage", required=True, ondelete="cascade")


class MpiZohoTeamMap(models.Model):
    _name = "mpi.zoho.desk.team.map"
    _description = "Team Map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    team_id = fields.Many2one("helpdesk.team", required=True, ondelete="cascade")
    desk_department_id = fields.Char(
        help="Desk department used when this team creates a ticket."
    )
    sync_outbound = fields.Boolean(
        string="Sync outbound",
        default=True,
        help="Odoo changes on this Helpdesk team are sent to Desk. "
        "Leave off until this team's inbound import has caught up.",
    )


class MpiZohoDepartmentMap(models.Model):
    _name = "mpi.zoho.desk.department.map"
    _description = "Department Map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    desk_department_id = fields.Char(required=True)
    desk_department_name = fields.Char()
    team_id = fields.Many2one(
        "helpdesk.team",
        ondelete="set null",
        help="Helpdesk team that receives inbound tickets from this department.",
    )
    sync_inbound = fields.Boolean(
        string="Sync inbound",
        default=False,
        help="Import this Desk department into its Helpdesk team. "
        "Turn on one department at a time. Register the webhook again afterwards.",
    )
    backfill_from = fields.Integer(
        default=1,
        help="Desk list offset for this department's backfill (1-based).",
    )
    backfill_done = fields.Boolean(
        string="Backfill done",
        default=False,
        help="This department's backfill list has been walked.",
    )

    def _auto_init(self):
        missing_sync = not self._column_exists("sync_inbound")
        missing_from = not self._column_exists("backfill_from")
        super()._auto_init()
        if not (missing_sync or missing_from):
            return
        cr = self.env.cr
        if missing_sync:
            cr.execute("UPDATE %s SET sync_inbound = true" % self._table)
        if missing_from:
            cr.execute(
                """
                UPDATE %s AS dept
                   SET backfill_from = conn.backfill_list_from
                  FROM mpi_zoho_desk_connection AS conn
                 WHERE dept.connection_id = conn.id
                   AND conn.backfill_list_from > 1
                   AND (
                        SELECT count(*)
                          FROM %s AS other
                         WHERE other.connection_id = conn.id
                   ) = 1
                """
                % (self._table, self._table)
            )

    def _column_exists(self, column):
        self.env.cr.execute(
            """
            SELECT 1
              FROM information_schema.columns
             WHERE table_name = %s
               AND column_name = %s
            """,
            (self._table, column),
        )
        return bool(self.env.cr.fetchone())

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if self.env.context.get("mpi_zoho_skip_dept_backfill"):
            return records
        starting = records.filtered("sync_inbound")
        if starting:
            starting.connection_id._schedule_backfill_once(reset_departments=False)
        return records

    def write(self, vals):
        result = super().write(vals)
        if vals.get("sync_inbound") is True and not self.env.context.get(
            "mpi_zoho_skip_dept_backfill"
        ):
            self.with_context(mpi_zoho_skip_dept_backfill=True).write(
                {"backfill_from": 1, "backfill_done": False}
            )
            self.connection_id._schedule_backfill_once(reset_departments=False)
        return result


class MpiZohoTagMap(models.Model):
    _name = "mpi.zoho.desk.tag.map"
    _description = "Tag Map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    desk_tag = fields.Char(required=True)
    tag_id = fields.Many2one(
        "helpdesk.tag",
        required=True,
        ondelete="cascade",
        help="Enterprise Helpdesk tag (helpdesk.tag).",
    )


class MpiZohoFieldMap(models.Model):
    _name = "mpi.zoho.desk.field.map"
    _description = "Custom field map"

    connection_id = fields.Many2one(
        "mpi.zoho.desk.connection", required=True, ondelete="cascade", index=True
    )
    desk_field = fields.Char(required=True)
    helpdesk_field = fields.Char(required=True)
