
import ast
import builtins
import io
import zipfile

from pathlib import PurePosixPath


# ============================================================
# ZIP SECURITY CONFIGURATION
# ============================================================

MAX_ZIP_SIZE = 25 * 1024 * 1024
MAX_EXTRACTED_SIZE = 50 * 1024 * 1024
MAX_FILES = 500
MAX_FILE_SIZE = 2 * 1024 * 1024


SUPPORTED_EXTENSIONS = {
    ".py",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".java",
    ".go",
    ".php",
    ".cs",
    ".cpp",
    ".c",
}


BUILTIN_NAMES = set(dir(builtins))


# ============================================================
# AST HELPER FUNCTIONS
# ============================================================

def get_assigned_names(target):
    """Extract variable names from assignment targets."""

    names = set()

    if isinstance(target, ast.Name):
        names.add(target.id)

    elif isinstance(target, (ast.Tuple, ast.List)):
        for element in target.elts:
            names.update(get_assigned_names(element))

    elif isinstance(target, ast.Starred):
        names.update(get_assigned_names(target.value))

    return names


def collect_scope_bindings(node):
    """
    Collect names assigned or declared inside a scope.
    Nested functions and classes are excluded.
    """

    bindings = set()
    global_names = set()
    nonlocal_names = set()

    class BindingVisitor(ast.NodeVisitor):

        def visit_FunctionDef(self, child):
            if child is node:
                bindings.add(child.name)

                for arg in (
                    child.args.posonlyargs
                    + child.args.args
                    + child.args.kwonlyargs
                ):
                    bindings.add(arg.arg)

                if child.args.vararg:
                    bindings.add(child.args.vararg.arg)

                if child.args.kwarg:
                    bindings.add(child.args.kwarg.arg)

                for statement in child.body:
                    self.visit(statement)

            else:
                bindings.add(child.name)

        def visit_AsyncFunctionDef(self, child):
            self.visit_FunctionDef(child)

        def visit_ClassDef(self, child):
            if child is node:
                bindings.add(child.name)

                for statement in child.body:
                    self.visit(statement)
            else:
                bindings.add(child.name)

        def visit_Lambda(self, child):
            if child is node:
                for arg in (
                    child.args.posonlyargs
                    + child.args.args
                    + child.args.kwonlyargs
                ):
                    bindings.add(arg.arg)

                if child.args.vararg:
                    bindings.add(child.args.vararg.arg)

                if child.args.kwarg:
                    bindings.add(child.args.kwarg.arg)

        def visit_Name(self, child):
            if isinstance(child.ctx, (ast.Store, ast.Del)):
                bindings.add(child.id)

        def visit_Import(self, child):
            for alias in child.names:
                bindings.add(alias.asname or alias.name.split(".")[0])

        def visit_ImportFrom(self, child):
            for alias in child.names:
                if alias.name != "*":
                    bindings.add(alias.asname or alias.name)

        def visit_Global(self, child):
            global_names.update(child.names)

        def visit_Nonlocal(self, child):
            nonlocal_names.update(child.names)

        def visit_ExceptHandler(self, child):
            if child.name:
                bindings.add(child.name)

            for statement in child.body:
                self.visit(statement)

    visitor = BindingVisitor()
    visitor.visit(node)

    return bindings, global_names, nonlocal_names


def find_unreachable_statements(statements):
    """
    Detect statements directly following an unconditional
    return, raise, break or continue.
    """

    findings = []
    terminated = False

    for statement in statements:

        if terminated:
            findings.append({
                "line": statement.lineno,
                "message": (
                    "Statement appears unreachable after "
                    "a return, raise, break or continue."
                ),
            })

        # Inspect nested blocks too.
        for field in (
            "body",
            "orelse",
            "finalbody",
        ):
            child_body = getattr(statement, field, None)

            if isinstance(child_body, list):
                findings.extend(
                    find_unreachable_statements(child_body)
                )

        if isinstance(statement, ast.Try):
            for handler in statement.handlers:
                findings.extend(
                    find_unreachable_statements(handler.body)
                )

        if isinstance(
            statement,
            (ast.Return, ast.Raise, ast.Break, ast.Continue),
        ):
            terminated = True

    return findings


# ============================================================
# PYTHON AST ANALYSIS
# ============================================================

def analyze_python_source(source: str, file_path: str) -> list:
    """
    Analyze Python source using AST.

    Detection rules:
    1. Syntax errors
    2. eval() / exec()
    3. Bare except
    4. Mutable default arguments
    5. Potential undefined variables
    6. Unused imports
    7. Unreachable code
    8. Dangerous function calls
    9. Division by zero
    10. Empty exception handlers

    Source code is never executed.
    """

    findings = []

    def add_finding(line, issue_type, severity, message, recommendation):
        findings.append({
            "file": file_path,
            "line": line or 1,
            "type": issue_type,
            "severity": severity,
            "message": message,
            "recommendation": recommendation,
        })

    # --------------------------------------------------------
    # Parse source code
    # --------------------------------------------------------

    try:
        tree = ast.parse(source, filename=file_path)

    except SyntaxError as exc:
        add_finding(
            exc.lineno,
            "Syntax Error",
            "High",
            exc.msg,
            "Fix the Python syntax error at this location.",
        )
        return findings

    # --------------------------------------------------------
    # 1. Potential undefined variables
    # --------------------------------------------------------

    class LoadVisitor(ast.NodeVisitor):

        def __init__(self):
            self.loads = []

        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Load):
                self.loads.append(node)

        def visit_FunctionDef(self, node):
            return

        def visit_AsyncFunctionDef(self, node):
            return

        def visit_ClassDef(self, node):
            return

        def visit_Lambda(self, node):
            return

    def check_undefined_variables(
        scope,
        available_names=None,
        is_module=False,
    ):

        available_names = set(available_names or [])

        local_names, global_names, nonlocal_names = (
            collect_scope_bindings(scope)
        )

        visitor = LoadVisitor()

        if isinstance(scope, ast.Module):
            for statement in scope.body:
                if not isinstance(
                    statement,
                    (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                ):
                    visitor.visit(statement)

        elif isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for statement in scope.body:
                visitor.visit(statement)

        elif isinstance(scope, ast.ClassDef):
            for statement in scope.body:
                if not isinstance(
                    statement,
                    (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
                ):
                    visitor.visit(statement)

        elif isinstance(scope, ast.Lambda):
            visitor.visit(scope.body)

        visible_names = (
            local_names
            | available_names
            | BUILTIN_NAMES
        )

        for name in global_names:
            visible_names.add(name)

        for name in nonlocal_names:
            visible_names.add(name)

        if is_module:
            visible_names.update(local_names)

        reported = set()

        for node in visitor.loads:

            if node.id not in visible_names and node.id not in reported:

                reported.add(node.id)

                add_finding(
                    node.lineno,
                    "Potential Undefined Variable",
                    "Medium",
                    f"'{node.id}' may be undefined in this scope.",
                    (
                        "Check whether the variable is declared, "
                        "imported or passed as an argument."
                    ),
                )

        # Analyze nested scopes independently.
        for child in ast.walk(scope):

            if child is scope:
                continue

            if isinstance(
                child,
                (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
            ):

                if isinstance(scope, ast.Module):
                    outer_names = local_names

                elif isinstance(scope, ast.ClassDef):
                    outer_names = available_names

                else:
                    outer_names = available_names | local_names

                check_undefined_variables(
                    child,
                    available_names=outer_names,
                )

    check_undefined_variables(tree, is_module=True)

    # --------------------------------------------------------
    # 2. Unused imports
    # --------------------------------------------------------

    imported_names = {}

    class ImportVisitor(ast.NodeVisitor):

        def visit_Import(self, node):
            for alias in node.names:
                name = alias.asname or alias.name.split(".")[0]
                imported_names[name] = node.lineno

        def visit_ImportFrom(self, node):
            for alias in node.names:
                if alias.name == "*":
                    continue

                name = alias.asname or alias.name
                imported_names[name] = node.lineno

    class UsageVisitor(ast.NodeVisitor):

        def __init__(self):
            self.used_names = set()

        def visit_Name(self, node):
            if isinstance(node.ctx, ast.Load):
                self.used_names.add(node.id)

    import_visitor = ImportVisitor()
    import_visitor.visit(tree)

    usage_visitor = UsageVisitor()
    usage_visitor.visit(tree)

    for name, line in imported_names.items():

        if name not in usage_visitor.used_names:

            add_finding(
                line,
                "Unused Import",
                "Low",
                f"Imported name '{name}' is not referenced.",
                "Remove the import if it is not required.",
            )

    # --------------------------------------------------------
    # 3. Unreachable code
    # --------------------------------------------------------

    def inspect_blocks(node):

        if isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef),
        ):
            blocks = [node.body]

        elif isinstance(node, (ast.If, ast.For, ast.AsyncFor, ast.While)):
            blocks = [node.body, node.orelse]

        elif isinstance(node, (ast.With, ast.AsyncWith)):
            blocks = [node.body]

        elif isinstance(node, ast.Try):
            blocks = [
                node.body,
                node.orelse,
                node.finalbody,
            ]
            blocks.extend(
                handler.body for handler in node.handlers
            )

        else:
            blocks = []

        for block in blocks:
            for item in find_unreachable_statements(block):

                add_finding(
                    item["line"],
                    "Unreachable Code",
                    "Medium",
                    item["message"],
                    "Remove or restructure the unreachable statement.",
                )

    for node in ast.walk(tree):
        inspect_blocks(node)

    # --------------------------------------------------------
    # 4. Dangerous functions
    # --------------------------------------------------------

    dangerous_calls = {
        "eval": "Dynamic expression evaluation detected.",
        "exec": "Dynamic code execution detected.",
        "system": "System command execution detected.",
        "popen": "System process execution detected.",
        "Popen": "Subprocess creation detected.",
        "call": "External process invocation detected.",
        "run": "External process execution detected.",
    }

    for node in ast.walk(tree):

        if not isinstance(node, ast.Call):
            continue

        function_name = None
        module_name = None

        if isinstance(node.func, ast.Name):
            function_name = node.func.id

        elif isinstance(node.func, ast.Attribute):
            function_name = node.func.attr

            if isinstance(node.func.value, ast.Name):
                module_name = node.func.value.id

        if function_name in {"eval", "exec"}:

            add_finding(
                node.lineno,
                "Potential Security Risk",
                "Medium",
                dangerous_calls[function_name],
                (
                    "Avoid executing dynamically supplied code, "
                    "especially from untrusted input."
                ),
            )

        elif (
            module_name == "os"
            and function_name in {"system", "popen"}
        ):

            add_finding(
                node.lineno,
                "Potential Security Risk",
                "High",
                dangerous_calls[function_name],
                (
                    "Avoid shell command construction with "
                    "untrusted input. Prefer safer APIs."
                ),
            )

        elif (
            module_name == "subprocess"
            and function_name in {"Popen", "call", "run"}
        ):

            shell_enabled = any(
                keyword.arg == "shell"
                and isinstance(keyword.value, ast.Constant)
                and keyword.value.value is True
                for keyword in node.keywords
            )

            add_finding(
                node.lineno,
                "Potential Security Risk",
                "High" if shell_enabled else "Medium",
                (
                    "Subprocess call uses shell=True."
                    if shell_enabled
                    else "Subprocess execution detected."
                ),
                (
                    "Avoid shell=True when possible. Pass commands "
                    "as argument lists and validate external input."
                ),
            )

    # --------------------------------------------------------
    # 5. Division by zero
    # --------------------------------------------------------

    for node in ast.walk(tree):

        if not isinstance(node, ast.BinOp):
            continue

        if not isinstance(
            node.op,
            (ast.Div, ast.FloorDiv, ast.Mod),
        ):
            continue

        divisor = node.right

        is_zero = (
            isinstance(divisor, ast.Constant)
            and isinstance(divisor.value, (int, float, complex))
            and not isinstance(divisor.value, bool)
            and divisor.value == 0
        )

        if is_zero:

            add_finding(
                node.lineno,
                "Potential Logic Bug",
                "High",
                "Division or modulo by zero detected.",
                "Check the divisor before performing this operation.",
            )

    # --------------------------------------------------------
    # 6. Empty exception handlers
    # --------------------------------------------------------

    for node in ast.walk(tree):

        if not isinstance(node, ast.ExceptHandler):
            continue

        meaningful_statements = [
            statement
            for statement in node.body
            if not (
                isinstance(statement, ast.Pass)
                or (
                    isinstance(statement, ast.Expr)
                    and isinstance(statement.value, ast.Constant)
                    and isinstance(statement.value.value, str)
                )
            )
        ]

        if not meaningful_statements:

            add_finding(
                node.lineno,
                "Empty Exception Handling",
                "Medium",
                "Exception handler does not perform any action.",
                (
                    "Handle the exception, log it, or re-raise it "
                    "instead of silently ignoring it."
                ),
            )

    # --------------------------------------------------------
    # 7. Bare except clauses
    # --------------------------------------------------------

    for node in ast.walk(tree):

        if isinstance(node, ast.ExceptHandler) and node.type is None:

            add_finding(
                node.lineno,
                "Code Quality Issue",
                "Medium",
                "Bare except clause detected.",
                "Catch specific exception types instead.",
            )

    # --------------------------------------------------------
    # 8. Mutable default arguments
    # --------------------------------------------------------

    for node in ast.walk(tree):

        if not isinstance(
            node,
            (ast.FunctionDef, ast.AsyncFunctionDef),
        ):
            continue

        defaults = (
            node.args.defaults
            + [
                default
                for default in node.args.kw_defaults
                if default is not None
            ]
        )

        for default in defaults:

            if isinstance(default, (ast.List, ast.Dict, ast.Set)):

                add_finding(
                    node.lineno,
                    "Potential Logic Bug",
                    "Medium",
                    (
                        "Mutable default argument detected "
                        f"in function '{node.name}'."
                    ),
                    (
                        "Use None as the default and create a new "
                        "mutable object inside the function."
                    ),
                )

    # --------------------------------------------------------
    # Remove duplicate findings
    # --------------------------------------------------------

    unique_findings = []
    seen = set()

    for finding in findings:

        key = (
            finding["line"],
            finding["type"],
            finding["message"],
        )

        if key not in seen:
            seen.add(key)
            unique_findings.append(finding)

    return sorted(
        unique_findings,
        key=lambda item: (item["line"], item["type"]),
    )


# ============================================================
# ZIP SOURCE ANALYSIS
# ============================================================

def analyze_source_zip(
    zip_content: bytes,
    stack_traces: list = None,
) -> dict:
    """
    Inspect ZIP source archives and perform Python AST analysis.
    """

    stack_traces = stack_traces or []

    source_files = []
    problematic_files = []
    skipped_files = []
    python_findings = []

    matched_files = set()

    if not zip_content:
        raise ValueError("Uploaded ZIP file is empty.")

    if len(zip_content) > MAX_ZIP_SIZE:
        raise ValueError(
            "ZIP file exceeds the maximum size of 25 MB."
        )

    try:
        archive = zipfile.ZipFile(io.BytesIO(zip_content))

    except zipfile.BadZipFile:
        raise ValueError("Invalid or corrupted ZIP file.")

    with archive:

        file_infos = [
            info
            for info in archive.infolist()
            if not info.is_dir()
        ]

        if len(file_infos) > MAX_FILES:
            raise ValueError(
                "ZIP contains too many files. Maximum is 500."
            )

        extracted_size = 0

        for info in file_infos:

            original_path = info.filename
            normalized_path = original_path.replace("\\", "/")
            file_path = str(PurePosixPath(normalized_path))

            # Path traversal protection
            if (
                file_path.startswith("/")
                or ".." in PurePosixPath(file_path).parts
            ):

                skipped_files.append({
                    "file": original_path,
                    "reason": "Unsafe file path.",
                })
                continue

            # Individual file size limit
            if info.file_size > MAX_FILE_SIZE:

                skipped_files.append({
                    "file": file_path,
                    "reason": "File exceeds 2 MB limit.",
                })
                continue

            extracted_size += info.file_size

            # Total extraction limit
            if extracted_size > MAX_EXTRACTED_SIZE:

                skipped_files.append({
                    "file": file_path,
                    "reason": "ZIP extraction exceeds 50 MB limit.",
                })
                break

            extension = PurePosixPath(file_path).suffix.lower()

            if extension not in SUPPORTED_EXTENSIONS:

                skipped_files.append({
                    "file": file_path,
                    "reason": "Unsupported file extension.",
                })
                continue

            try:
                content_bytes = archive.read(info)

                content = content_bytes.decode(
                    "utf-8-sig",
                    errors="replace",
                )

            except Exception:
                skipped_files.append({
                    "file": file_path,
                    "reason": "Could not read file.",
                })
                continue

            lines = content.splitlines()

            file_record = {
                "file": file_path,
                "extension": extension,
                "line_count": len(lines),
                "size": info.file_size,
            }

            source_files.append(file_record)

            # Python AST analysis
            if extension == ".py":

                findings = analyze_python_source(
                    source=content,
                    file_path=file_path,
                )

                python_findings.extend(findings)

                if findings:

                    problematic_files.append({
                        "file": file_path,
                        "findings_count": len(findings),
                    })

            # Stack trace matching
            for trace in stack_traces:

                if not isinstance(trace, dict):
                    continue

                trace_file = str(
                    trace.get("file", "")
                ).replace("\\", "/")

                if not trace_file:
                    continue

                trace_path = str(
                    PurePosixPath(trace_file)
                )

                if (
                    trace_path == file_path
                    or file_path.endswith("/" + trace_path)
                ):

                    matched_files.add(file_path)

                    line_number = trace.get("line")

                    if (
                        isinstance(line_number, int)
                        and not isinstance(line_number, bool)
                    ):

                        file_record.setdefault(
                            "matched_lines", []
                        ).append(line_number)

    # --------------------------------------------------------
    # Summary
    # --------------------------------------------------------

    python_files_analyzed = sum(
        1
        for item in source_files
        if item["extension"] == ".py"
    )

    return {
        "summary": {
            "source_files_found": len(source_files),
            "matched_files": len(matched_files),
            "skipped_files": len(skipped_files),
            "problematic_files": len(problematic_files),
            "python_files_analyzed": python_files_analyzed,
            "python_findings_count": len(python_findings),
        },

        "source_files": source_files,

        "matched_files": sorted(matched_files),

        "problematic_files": problematic_files,

        "skipped_files": skipped_files,

        "python_analysis": {
            "files_analyzed": python_files_analyzed,
            "findings_count": len(python_findings),
            "findings": python_findings,
        },

        "analysis_method": (
            "ZIP source inspection, stack trace matching "
            "and Python AST-based static analysis"
        ),

        "limitations": [
            "Python AST analysis only supports Python source files.",
            "AST findings are static analysis suggestions, "
            "not confirmed runtime bugs.",
            "JavaScript, Java and other supported source files "
            "are inventoried but not AST-analyzed.",
            "Undefined variable detection is conservative and "
            "may miss dynamic or complex scope behavior.",
            "Stack trace matching identifies file locations "
            "but does not prove the root cause.",
            "Uploaded source code is never executed.",
        ],
    }
