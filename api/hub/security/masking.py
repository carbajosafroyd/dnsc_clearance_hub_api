def mask_student_id(student_id: str) -> str:
    """
    R16: Masks student IDs for public or posted reports.
    Example: '2023-59928' -> '2023-*****'
    """
    if not student_id:
        return ""
    if "-" in student_id:
        prefix, suffix = student_id.split("-", 1)
        return f"{prefix}-{'*' * len(suffix)}"
    if len(student_id) > 4:
        return f"{student_id[:4]}{'*' * (len(student_id) - 4)}"
    return "****"
