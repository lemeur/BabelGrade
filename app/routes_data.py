"""Per-owner data export / import routes (2026-12-12, step 3 of the accounts
lot). Any authenticated account (user OR admin) can move their OWN data —
this is not an admin surface, it is a personal backup tool.

* GET  /api/data/export        — download the caller's portable backup (zip)
* POST /api/data/import        — upload a backup zip (multipart, field ``file``)
                                 into the caller's account

Scoping is by the caller's own account only (owner_var); a teacher can never
export or import another teacher's data. Re-importing the same backup for the
same account is refused (409) by the ``data_imports`` registry.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File
from fastapi.responses import Response

from . import auth, config, dataio

router = APIRouter()


def _me() -> int:
    o = auth.current_owner()
    if o is None:
        raise HTTPException(401, "authentication required")
    return o


@router.get("/api/data/export")
def export_my_data():
    """The caller's full personal backup as a zip download."""
    me = _me()
    blob = dataio.export_data(me, config.UPLOAD_DIR)
    return Response(
        content=blob,
        media_type="application/zip",
        headers={"Content-Disposition":
                 'attachment; filename="babelgrade-backup.zip"'})


@router.post("/api/data/import")
def import_my_data(file: UploadFile = File(...)):
    """Import a previously-exported backup into the caller's account."""
    me = _me()
    blob = file.file.read()
    try:
        res = dataio.import_data(me, blob, config.UPLOAD_DIR)
    except LookupError:
        raise HTTPException(409, "this backup was already imported to this "
                                  "account")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return res
