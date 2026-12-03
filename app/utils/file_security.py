import os
import uuid
from werkzeug.utils import secure_filename

PDF_MAGIC_HEADER = b"%PDF-"
PNG_MAGIC_HEADER = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC_HEADER = b"\xff\xd8\xff"


def allowed_extension(filename: str, allowed: set[str]) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in allowed


def validate_file_magic(file_storage, allowed_exts: set[str]) -> tuple[bool, str]:
    """Validate file extension and magic header bytes."""
    filename = secure_filename(file_storage.filename or "")
    if not filename or "." not in filename:
        return False, "Invalid filename."
    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in allowed_exts:
        return False, f"File extension '.{ext}' is not permitted."

    stream = file_storage.stream
    pos = stream.tell()
    header = stream.read(16)
    stream.seek(pos)

    if ext == "pdf" and not header.startswith(PDF_MAGIC_HEADER):
        return False, "Uploaded file is not a valid PDF document."
    if ext == "png" and not header.startswith(PNG_MAGIC_HEADER):
        return False, "Uploaded file is not a valid PNG image."
    if ext in {"jpg", "jpeg"} and not header.startswith(JPEG_MAGIC_HEADER):
        return False, "Uploaded file is not a valid JPEG image."

    return True, ext


def save_uploaded_file(file_storage, target_dir: str, prefix: str = "file") -> tuple[str, str, int]:
    """Save an uploaded file with a safe UUID filename and return (original, stored, size)."""
    os.makedirs(target_dir, exist_ok=True)
    original_name = secure_filename(file_storage.filename or f"{prefix}.bin")
    ext = original_name.rsplit(".", 1)[1].lower() if "." in original_name else "bin"
    stored_name = f"{prefix}_{uuid.uuid4().hex}.{ext}"
    full_path = safe_join_path(target_dir, stored_name)
    file_storage.save(full_path)
    size = os.path.getsize(full_path)
    return original_name, stored_name, size


def safe_join_path(base_dir: str, filename: str) -> str:
    """Prevent path traversal when resolving stored file paths."""
    base_abs = os.path.abspath(base_dir)
    clean_name = os.path.basename(filename)
    candidate = os.path.abspath(os.path.join(base_abs, clean_name))
    if not candidate.startswith(base_abs + os.sep) and candidate != base_abs:
        raise ValueError("Unsafe file path detected.")
    return candidate
