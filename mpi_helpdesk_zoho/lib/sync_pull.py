# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

"""Pull pacing and side-content rules for Ticket Sync."""

COMMIT_EVERY = 1
COMMIT_EVERY_CRON_BACKFILL = 1
CATCHUP_TICKET_CAP = 300
PAGE_SIZE = 50
BACKFILL_THREAD_POST_CAP = 5


def commit_batch_size(*, backfill, cron_id):
    """Commit every ticket. A batch holds row locks across the next Desk HTTP calls."""
    if backfill and cron_id:
        return COMMIT_EVERY_CRON_BACKFILL
    return COMMIT_EVERY


def list_ticket_params(*, start, page_size=PAGE_SIZE, department_ids=None, sort_by="-modifiedTime"):
    """Build Desk GET /tickets query params. Newest modified tickets come first."""
    params = {
        "from": start,
        "limit": page_size,
        "sortBy": sort_by,
    }
    if department_ids:
        params["departmentIds"] = ",".join(str(dept_id) for dept_id in department_ids)
    return params


def should_sync_side_content(*, is_new, backfill, force_side_content=False):
    """Threads and attachments: new tickets, backfill, or webhook-forced events."""
    return bool(is_new or backfill or force_side_content)


def lookback_page_exhausted(closed_times, cutoff):
    """True when every row is closed strictly before cutoff.

    None means the ticket is open or the close time did not parse. Those rows
    keep the scan going. Used after a newest-first list so older pages can stop.
    """
    if not closed_times or cutoff is None:
        return False
    for closed in closed_times:
        if closed is None or closed >= cutoff:
            return False
    return True


def defer_attachment_binaries(*, backfill):
    """During Backfill store name+URL only; binaries come later via webhook/catch-up create."""
    return bool(backfill)


def partner_cache_key(*, email=None, vat=None, name=None, contact_id=None, account_id=None):
    """Stable cache key. Returns None when identity is empty (do not cache)."""
    key = (
        (contact_id or "").strip(),
        (account_id or "").strip(),
        (email or "").strip().lower(),
        (vat or "").strip().upper(),
        (name or "").strip().lower(),
    )
    if not any(key):
        return None
    return key
