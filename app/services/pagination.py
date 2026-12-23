"""Opaque keyset cursors for newest-first lists.

Unlike OFFSET, a keyset cursor stays correct while new rows arrive: the next page starts
strictly after the last row the client saw, wherever that row now sits. Tables with UUID keys
page by (created_at, id), where `id` breaks ties between rows created in the same transaction
(they share a `now()` timestamp). The outbox's increasing BIGSERIAL id orders it on its own.
"""

import base64
from datetime import UTC, datetime
from uuid import UUID

from app.errors import BadRequest

_MAX_BIGINT = 2**63 - 1


def encode_cursor(created_at: datetime, row_id: UUID) -> str:
    raw = f"{created_at.isoformat()}|{row_id.hex}"
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        created_raw, id_raw = raw.split("|")
        created_at = datetime.fromisoformat(created_raw)
        row_id = UUID(hex=id_raw)
        if created_at.tzinfo is None:
            raise _invalid_cursor()
        # The driver converts to UTC too; doing it here catches a time that leaves the range of
        # years datetime supports.
        return created_at.astimezone(UTC), row_id
    # ValueError also covers binascii.Error and UnicodeDecodeError.
    except (ValueError, OverflowError):
        raise _invalid_cursor() from None


def encode_id_cursor(row_id: int) -> str:
    return base64.urlsafe_b64encode(str(row_id).encode()).decode().rstrip("=")


def decode_id_cursor(cursor: str) -> int:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
    except ValueError:  # also covers binascii.Error and UnicodeDecodeError
        raise _invalid_cursor() from None
    # isascii: isdigit alone also accepts characters such as '²', which int() rejects.
    if not (raw.isascii() and raw.isdigit()):
        raise _invalid_cursor()
    row_id = int(raw)
    if row_id > _MAX_BIGINT:  # the driver refuses to send it to a BIGINT column
        raise _invalid_cursor()
    return row_id


def _invalid_cursor() -> BadRequest:
    return BadRequest("invalid_cursor", "The cursor is malformed. Pass next_cursor back unchanged.")
