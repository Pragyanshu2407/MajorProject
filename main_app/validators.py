import os

from django.core.exceptions import ValidationError
from django.template.defaultfilters import filesizeformat

# Content "magic byte" signatures, checked against the file's actual bytes so a
# malicious upload can't get through just by wearing a trusted extension.
_SIGNATURES = {
    b'\xff\xd8\xff': 'jpg',
    b'\x89PNG\r\n\x1a\n': 'png',
    b'GIF87a': 'gif',
    b'GIF89a': 'gif',
    b'%PDF-': 'pdf',
    b'PK\x03\x04': 'zip-based',  # docx / pptx / xlsx are zip containers
    b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1': 'ole',  # legacy .doc / .ppt / .xls
}

# Which sniffed content-kind(s) are acceptable for a given extension.
_EXTENSION_KINDS = {
    'jpg': {'jpg'},
    'jpeg': {'jpg'},
    'png': {'png'},
    'gif': {'gif'},
    'pdf': {'pdf'},
    'doc': {'ole'},
    'ppt': {'ole'},
    'docx': {'zip-based'},
    'pptx': {'zip-based'},
}


def _sniff_kind(fileobj):
    fileobj.seek(0)
    header = fileobj.read(8)
    fileobj.seek(0)
    for signature, kind in _SIGNATURES.items():
        if header.startswith(signature):
            return kind
    return None


def validate_upload(fileobj, *, allowed_extensions, max_mb):
    """Validate an uploaded file's extension, size, and actual content type.

    Raises ValidationError with a user-facing message if the file is too
    large, has a disallowed extension, or its content doesn't match what
    the extension claims (e.g. a renamed executable).
    """
    ext = os.path.splitext(fileobj.name)[1].lower().lstrip('.')
    if ext not in allowed_extensions:
        raise ValidationError(
            "Unsupported file type '.%s'. Allowed types: %s."
            % (ext, ', '.join(sorted(allowed_extensions)))
        )

    max_bytes = max_mb * 1024 * 1024
    if fileobj.size > max_bytes:
        raise ValidationError(
            "File too large (%s). Maximum allowed size is %s."
            % (filesizeformat(fileobj.size), filesizeformat(max_bytes))
        )

    expected_kinds = _EXTENSION_KINDS.get(ext)
    if expected_kinds:
        actual_kind = _sniff_kind(fileobj)
        if actual_kind not in expected_kinds:
            raise ValidationError(
                "This file's content doesn't match a '.%s' file. "
                "It may be corrupted or have the wrong extension." % ext
            )


def validate_leave_attachment(fileobj):
    validate_upload(
        fileobj,
        allowed_extensions={'pdf', 'jpg', 'jpeg', 'png'},
        max_mb=5,
    )


def validate_fee_receipt(fileobj):
    validate_upload(
        fileobj,
        allowed_extensions={'pdf', 'jpg', 'jpeg', 'png'},
        max_mb=5,
    )


def validate_note_file(fileobj):
    validate_upload(
        fileobj,
        allowed_extensions={'pdf', 'doc', 'docx', 'ppt', 'pptx'},
        max_mb=15,
    )


def validate_profile_pic_size(fileobj, max_mb=2):
    max_bytes = max_mb * 1024 * 1024
    if fileobj.size > max_bytes:
        raise ValidationError(
            "Image too large (%s). Maximum allowed size is %s."
            % (filesizeformat(fileobj.size), filesizeformat(max_bytes))
        )
