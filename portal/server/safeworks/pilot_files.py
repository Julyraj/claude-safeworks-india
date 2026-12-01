"""Small, authenticated evidence downloads for operational registers."""

import base64
import binascii
import hashlib
from pathlib import PurePath
from urllib.parse import quote
from pydantic import Field
from starlette.responses import Response
from .schemas import In
from .errors import bad_request


class EvidenceFile(In):
    name: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=4, max_length=5592408)

    def verified(self):
        try:
            raw = base64.b64decode(self.content, validate=True)
        except (binascii.Error, ValueError):
            raise bad_request("The evidence file could not be decoded.")
        if not raw or len(raw) > 4 * 1024 * 1024:
            raise bad_request("Choose a file of up to 4 MB.")
        mime = next(
            (
                v
                for prefix, v in (
                    (b"%PDF-", "application/pdf"),
                    (b"\xff\xd8\xff", "image/jpeg"),
                    (b"\x89PNG\r\n\x1a\n", "image/png"),
                )
                if raw.startswith(prefix)
            ),
            None,
        )
        if not mime:
            raise bad_request("Choose a PDF, JPEG or PNG document.")
        return {
            "name": PurePath(self.name.replace("\\", "/")).name,
            "content": self.content,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "mime": mime,
        }


def download_file(stored):
    return Response(
        base64.b64decode(stored["content"]),
        media_type=stored["mime"],
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''" + quote(stored["name"], safe=""),
            "Cache-Control": "private, no-store",
            "Vary": "Authorization",
            "X-Content-Type-Options": "nosniff",
        },
    )
