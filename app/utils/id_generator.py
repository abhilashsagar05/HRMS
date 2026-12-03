import re
from sqlalchemy import func


def generate_sequential_code(model_cls, column_name: str, prefix: str, padding: int = 4) -> str:
    """Generate the next sequential code such as YULA-CAN-0001."""
    col = getattr(model_cls, column_name)
    existing_codes = [row[0] for row in model_cls.query.with_entities(col).all() if row[0]]
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$")
    max_num = 0
    for code in existing_codes:
        m = pattern.match(code)
        if m:
            num = int(m.group(1))
            if num > max_num:
                max_num = num
    return f"{prefix}{max_num + 1:0{padding}d}"
