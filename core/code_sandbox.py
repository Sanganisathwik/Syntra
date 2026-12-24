"""
Hardened Python Code Execution Sandbox & AST Safety Verifier.
- Blocks dunder attributes (__builtins__, __class__, etc.), reflection (getattr/setattr/vars/dir),
  forbidden built-ins, and prohibited module/dotted calls across AST Call and Attribute nodes.
- Executes code inside an isolated multiprocessing.Process with enforced timeout termination.
"""

import ast
import io
import multiprocessing
import sys
import traceback
from typing import Dict, Any, Tuple, Optional
import pandas as pd
import numpy as np


class SecurityError(Exception):
    pass


FORBIDDEN_CALLS = {
    "os.system",
    "subprocess.Popen",
    "subprocess.run",
    "subprocess.call",
    "shutil.rmtree",
    "eval",
    "exec",
    "open",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "vars",
    "dir",
    "globals",
    "locals",
    "socket",
    "pd.read_csv",
    "pd.read_parquet",
    "pd.read_json",
    "pd.read_excel",
    "pd.read_pickle",
    "pd.read_sql",
    "pd.read_html",
    "pd.read_xml",
    "pd.read_feather",
    "pd.read_orc",
    "pd.read_hdf",
    "pd.read_clipboard",
    "duckdb.connect",
}

FORBIDDEN_IO_ATTRS = {
    "read_csv",
    "read_parquet",
    "read_json",
    "read_excel",
    "read_pickle",
    "read_sql",
    "read_sql_query",
    "read_sql_table",
    "read_html",
    "read_xml",
    "read_feather",
    "read_orc",
    "read_hdf",
    "read_fwf",
    "read_clipboard",
    "to_csv",
    "to_parquet",
    "to_pickle",
    "to_excel",
    "to_sql",
    "to_json",
    "to_hdf",
    "to_feather",
    "to_orc",
    "to_clipboard",
    "system",
    "popen",
    "spawn",
    "load",
    "loads",
}

FORBIDDEN_NAMES = {
    "__builtins__",
    "__import__",
    "__loader__",
    "__spec__",
    "eval",
    "exec",
    "open",
    "compile",
    "getattr",
    "setattr",
    "delattr",
    "vars",
    "dir",
    "globals",
    "locals",
}

FORBIDDEN_MODULES = {
    "os",
    "subprocess",
    "socket",
    "sys",
    "shutil",
    "urllib",
    "requests",
    "http",
    "pathlib",
    "importlib",
    "ctypes",
    "multiprocessing",
}

SAFE_BUILTINS = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "float": float,
    "int": int,
    "len": len,
    "list": list,
    "max": max,
    "min": min,
    "pow": pow,
    "print": print,
    "range": range,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "Exception": Exception,
    "ValueError": ValueError,
    "KeyError": KeyError,
}


def _reconstruct_dotted_name(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _reconstruct_dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _build_safe_pandas_namespace() -> Any:
    """Exposes only in-memory computation primitives of pandas (zero file/network I/O)."""
    from types import SimpleNamespace

    return SimpleNamespace(
        DataFrame=pd.DataFrame,
        Series=pd.Series,
        Index=pd.Index,
        to_numeric=pd.to_numeric,
        to_datetime=pd.to_datetime,
        concat=pd.concat,
        merge=pd.merge,
        isna=pd.isna,
        notna=pd.notna,
        isnull=pd.isnull,
        notnull=pd.notnull,
        cut=pd.cut,
        qcut=pd.qcut,
        date_range=pd.date_range,
        Timedelta=pd.Timedelta,
        Timestamp=pd.Timestamp,
    )


def _sandbox_worker(
    code_str: str,
    input_dataframes: Dict[str, pd.DataFrame],
    allow_duckdb: bool,
    conn_pipe: Any,
) -> None:
    """Top-level picklable worker function for multiprocessing.Process execution."""
    import re as _re
    import duckdb  # imported inside worker if allowed

    local_scope: Dict[str, Any] = {
        "pd": _build_safe_pandas_namespace(),
        "np": np,
        **{f"df_{k}": v.copy() for k, v in input_dataframes.items()},
        "tables": {k: v.copy() for k, v in input_dataframes.items()},
        "result": None,
    }
    con = None
    if allow_duckdb:
        import polars as pl
        con = duckdb.connect(":memory:")
        for tbl_name, df in input_dataframes.items():
            con.register(tbl_name, df)
        # Lock down DuckDB external file/network access inside sandbox
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")

        forbidden_sql_kw = _re.compile(
            r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|ATTACH|COPY|EXPORT|IMPORT|PRAGMA|SET|CALL|LOAD|INSTALL|READ_CSV|READ_CSV_AUTO|READ_PARQUET|READ_JSON|READ_TEXT|GLOB)\b",
            _re.IGNORECASE,
        )

        def _run_readonly_sql(query: str) -> list:
            clean = query.strip().rstrip(";")
            upper = clean.lstrip("(").upper()
            if not (upper.startswith("SELECT") or upper.startswith("WITH")):
                raise ValueError("Only read-only SELECT or WITH SQL queries are permitted.")
            if forbidden_sql_kw.search(clean):
                raise ValueError("Prohibited SQL keyword or external reader function detected.")
            arrow_tbl = con.sql(clean).to_arrow_table()
            df_res = pl.from_arrow(arrow_tbl).to_pandas()
            for col in df_res.columns:
                if pd.api.types.is_datetime64_any_dtype(df_res[col]):
                    df_res[col] = df_res[col].astype(str)
            df_res = df_res.head(200)
            df_res = df_res.where(pd.notna(df_res), "")
            return df_res.to_dict(orient="records")

        local_scope["run_readonly_sql"] = _run_readonly_sql

    old_stdout = sys.stdout
    redirected_output = io.StringIO()
    sys.stdout = redirected_output

    try:
        exec(code_str, {"__builtins__": SAFE_BUILTINS}, local_scope)
        sys.stdout = old_stdout
        stdout_text = redirected_output.getvalue()

        res = local_scope.get("result")
        # Ensure picklable return
        if isinstance(res, pd.DataFrame):
            res = res.to_dict(orient="records")

        conn_pipe.send({
            "success": True,
            "error": None,
            "traceback": None,
            "stdout": stdout_text,
            "result": res,
        })
    except Exception as exc:
        sys.stdout = old_stdout
        conn_pipe.send({
            "success": False,
            "error": str(exc),
            "traceback": traceback.format_exc(),
            "result": None,
        })
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass
        conn_pipe.close()


class CodeSandbox:
    FORBIDDEN_CALLS = FORBIDDEN_CALLS
    FORBIDDEN_MODULES = FORBIDDEN_MODULES

    @classmethod
    def verify_ast_safety(cls, code_str: str) -> Tuple[bool, Optional[str]]:
        try:
            tree = ast.parse(code_str)
        except SyntaxError as e:
            return False, f"Syntax Error in code: {e}"

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_pkg = alias.name.split(".")[0]
                    if root_pkg in cls.FORBIDDEN_MODULES:
                        return False, f"Prohibited module import: '{alias.name}'"
            elif isinstance(node, ast.ImportFrom):
                if node.module and node.module.split(".")[0] in cls.FORBIDDEN_MODULES:
                    return False, f"Prohibited module import from: '{node.module}'"
            elif isinstance(node, ast.Name):
                if node.id in FORBIDDEN_NAMES or node.id.startswith("__"):
                    return False, f"Prohibited identifier: '{node.id}'"
            elif isinstance(node, ast.Attribute):
                if node.attr.startswith("__"):
                    return False, f"Prohibited dunder attribute access: '{node.attr}'"
                if node.attr in FORBIDDEN_IO_ATTRS:
                    return False, f"Prohibited I/O attribute access: '{node.attr}'"
                dotted = _reconstruct_dotted_name(node)
                if dotted and dotted in cls.FORBIDDEN_CALLS:
                    return False, f"Prohibited call/attribute: '{dotted}'"
            elif isinstance(node, ast.Call):
                dotted = _reconstruct_dotted_name(node.func)
                if dotted and (
                    dotted in cls.FORBIDDEN_CALLS
                    or dotted.split(".")[-1] in FORBIDDEN_NAMES
                    or dotted.split(".")[-1] in FORBIDDEN_IO_ATTRS
                ):
                    return False, f"Prohibited call: '{dotted}'"

        return True, None

    @classmethod
    def execute_analysis(
        cls,
        code_str: str,
        input_dataframes: Dict[str, pd.DataFrame],
        timeout_seconds: int = 15,
        allow_duckdb: bool = False,
    ) -> Dict[str, Any]:
        """
        Verifies AST safety and executes Python code inside an isolated multiprocessing.Process
        with hard timeout termination.
        """
        is_safe, error_msg = cls.verify_ast_safety(code_str)
        if not is_safe:
            return {
                "success": False,
                "error": f"Security Violation: {error_msg}",
                "traceback": None,
                "result": None,
            }

        ctx = multiprocessing.get_context("spawn")
        parent_conn, child_conn = ctx.Pipe(duplex=False)
        proc = ctx.Process(
            target=_sandbox_worker,
            args=(code_str, input_dataframes, allow_duckdb, child_conn),
        )
        proc.start()
        child_conn.close()

        if parent_conn.poll(timeout_seconds):
            try:
                payload = parent_conn.recv()
            except EOFError:
                payload = {
                    "success": False,
                    "error": "Sandbox process exited without returning data.",
                    "traceback": None,
                    "result": None,
                }
        else:
            proc.terminate()
            proc.join(timeout=2)
            if proc.is_alive():
                proc.kill()
            parent_conn.close()
            return {
                "success": False,
                "error": f"Execution Timeout: exceeded {timeout_seconds}s limit.",
                "traceback": None,
                "result": None,
            }

        parent_conn.close()
        proc.join(timeout=timeout_seconds)
        if proc.is_alive():
            proc.terminate()
            proc.join(timeout=2)
        return payload
