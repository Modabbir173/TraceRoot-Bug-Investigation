
import ast
import re


ERROR_PATTERN = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)?"
    r"(?:ERROR|CRITICAL|FATAL)\b"
    r"|^\s*[A-Za-z_][A-Za-z0-9_]*(?:Error|Exception)\s*:",
    re.IGNORECASE,
)

WARNING_PATTERN = re.compile(
    r"^\s*(?:\[[^\]]+\]\s*)?WARNING\b"
    r"|^\s*(?:WARN)\b",
    re.IGNORECASE,
)

STACK_PATTERN = re.compile(
    r'File "([^"]+)", line (\d+)'
)

PYTHON_MARKERS = [
    r"^\s*def\s+\w+\s*\(",
    r"^\s*class\s+\w+",
    r"^\s*import\s+[\w.]+",
    r"^\s*from\s+[\w.]+\s+import\s+",
    r"^\s*if\s+.+:",
    r"^\s*for\s+.+:",
    r"^\s*return\b",
    r"^\s*@\w+",
]

RULES = {
    "Timeout": ["timeout", "timed out", "deadline exceeded"],
    "Connection Refused": ["connection refused"],
    "Permission Denied": ["permission denied"],
    "Missing Module": ["modulenotfounderror", "no module named"],
    "Key Error": ["keyerror"],
    "Type Error": ["typeerror"],
    "Attribute Error": ["attributeerror"],
    "Database Error": ["integrityerror", "operationalerror"],
    "Syntax Error": ["syntaxerror"],
    "File Not Found": ["filenotfounderror"],
    "Memory Error": ["memoryerror"],
}


def looks_like_python_source(content: str) -> bool:
    """Detect Python source code, including code saved as .txt."""

    try:
        tree = ast.parse(content)

        code_nodes = (
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.Import,
            ast.ImportFrom,
        )

        if any(isinstance(node, code_nodes) for node in tree.body):
            return True

    except SyntaxError:
        pass

    marker_count = sum(
        1
        for pattern in PYTHON_MARKERS
        if re.search(pattern, content, re.MULTILINE)
    )

    return marker_count >= 3


def analyze_log(content: str, filename: str = "") -> dict:
    lines = content.splitlines()

    # Do not treat Python source code as application logs.
    if looks_like_python_source(content):
        return {
            "summary": {
                "total_lines": len(lines),
                "error_count": 0,
                "warning_count": 0,
                "stack_trace_count": 0,
            },
            "errors": [],
            "warnings": [],
            "stack_traces": [],
            "root_causes": [],
            "analysis_method": "Python source detection",
            "limitations": [
                "The uploaded file appears to contain Python source code, "
                "not application logs.",
                "Log analysis was skipped to prevent false-positive errors.",
                "Upload the source code as a ZIP file to use Source Code Analysis.",
            ],
        }

    errors = []
    warnings = []
    stack_traces = []

    for line_number, line in enumerate(lines, start=1):
        if ERROR_PATTERN.search(line):
            errors.append({
                "line": line_number,
                "content": line.strip(),
            })

        if WARNING_PATTERN.search(line):
            warnings.append({
                "line": line_number,
                "content": line.strip(),
            })

        stack_match = STACK_PATTERN.search(line)

        if stack_match:
            stack_traces.append({
                "line": line_number,
                "file": stack_match.group(1),
                "line_number": int(stack_match.group(2)),
                "content": line.strip(),
            })

    # Search root-cause keywords only in actual error/exception lines.
    error_context = " ".join(
        item["content"] for item in errors
    ).lower()

    root_causes = []

    for cause, keywords in RULES.items():
        if any(keyword in error_context for keyword in keywords):
            root_causes.append(cause)

    return {
        "summary": {
            "total_lines": len(lines),
            "error_count": len(errors),
            "warning_count": len(warnings),
            "stack_trace_count": len(stack_traces),
        },
        "errors": errors,
        "warnings": warnings,
        "stack_traces": stack_traces,
        "root_causes": root_causes,
        "analysis_method": "Severity-based log pattern matching",
        "limitations": [
            "Results are rule-based suggestions, not proven root causes.",
            "Some application-specific error formats may not be detected.",
        ],
    }
