# Part of mpi_helpdesk_zoho. See LICENSE file for full copyright and licensing details.

"""Decide whether an Attachment is stored, linked, skipped, or rejected."""

DEFAULT_MAX_BYTES = 10 * 1024 * 1024

DEFAULT_MIME_ALLOW = frozenset(
    {
        "image/jpeg",
        "image/png",
        "image/gif",
        "image/webp",
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
        "audio/mpeg",
        "audio/mp3",
        "audio/wav",
        "audio/x-wav",
        "audio/ogg",
        "audio/mp4",
        "audio/aac",
        "audio/x-m4a",
        "audio/webm",
    }
)

_DIRECTION_ALLOWS = {
    "both": frozenset({"desk_to_odoo", "odoo_to_desk"}),
    "odoo_to_desk": frozenset({"odoo_to_desk"}),
    "desk_to_odoo": frozenset({"desk_to_odoo"}),
}


def decide_attachment(
    *,
    size_bytes,
    mimetype,
    travel,
    direction,
    max_bytes=DEFAULT_MAX_BYTES,
    mime_allow=DEFAULT_MIME_ALLOW,
):
    """Return store | url_only | reject | skip.

    ``store`` requires a known size that is within ``max_bytes``. A missing or
    zero size means the body has not been checked yet, so the file stays a URL.
    """
    allowed_travel = _DIRECTION_ALLOWS.get(direction, frozenset())
    if travel not in allowed_travel:
        return "skip"
    if mimetype not in mime_allow:
        return "reject"
    try:
        known_size = int(size_bytes)
    except (TypeError, ValueError):
        known_size = 0
    if known_size <= 0 or known_size > max_bytes:
        return "url_only"
    return "store"


def apply_backfill_defer(decision, *, mimetype, defer_binaries):
    """Backfill keeps non-image files as name+URL. Images are stored so they display."""
    if decision == "store" and defer_binaries and not str(mimetype or "").startswith("image/"):
        return "url_only"
    return decision
