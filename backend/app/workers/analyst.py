"""Analyst: exact arithmetic on a short expression. It parses with the ast module and never calls eval."""

import ast
import operator
import re

from ..errors import WorkerError
from .base import WorkerContext, WorkerOutput, WorkerSpec

OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
MAX_EXPRESSION = 80


def is_arithmetic_request(task: str) -> bool:
    return re.search(r"\d\s*[-+*/]\s*\d", task) is not None


def extract_expression(task: str) -> str | None:
    match = re.search(r"[\d\.\s\+\-\*/\(\)]*\d[\d\.\s\+\-\*/\(\)]*", task)
    return match.group(0).strip() if match and is_arithmetic_request(match.group(0)) else None


def evaluate(expression: str) -> float:
    if len(expression) > MAX_EXPRESSION:
        raise WorkerError(
            "ANALYST_INPUT_INVALID", "Expression is too long", transient=False, reason="validation_failed"
        )
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise WorkerError(
            "ANALYST_INPUT_INVALID", "Expression is not arithmetic", transient=False, reason="validation_failed"
        ) from exc

    def walk(node: ast.AST, depth: int) -> float:
        if depth > 20:
            raise WorkerError(
                "ANALYST_INPUT_INVALID", "Expression is nested too deeply", transient=False, reason="validation_failed"
            )
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            left, right = walk(node.left, depth + 1), walk(node.right, depth + 1)
            if isinstance(node.op, ast.Div) and right == 0:
                raise WorkerError(
                    "ANALYST_DIVIDE_BY_ZERO", "Division by zero", transient=False, reason="validation_failed"
                )
            return OPERATORS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -walk(node.operand, depth + 1)
        raise WorkerError(
            "ANALYST_INPUT_INVALID", "Only numbers and + - * / are allowed", transient=False, reason="validation_failed"
        )

    return walk(tree.body, 0)


async def run(context: WorkerContext) -> WorkerOutput:
    expression = extract_expression(context.task) or extract_expression(context.instruction)
    if expression is None:
        raise WorkerError(
            "ANALYST_INPUT_INVALID", "No arithmetic expression found", transient=False, reason="validation_failed"
        )
    value = evaluate(expression)
    rendered = f"{value:.6g}"
    return WorkerOutput(status="ok", output=f"{expression} = {rendered}", citations=[f"calc:{expression}"])


SPEC = WorkerSpec(
    name="analyst",
    description="Exact arithmetic on +, -, *, / over numbers. Parsed with ast; no names or calls are evaluated.",
    required_role="reader",
    side_effect=False,
    requires_idempotency_key=False,
    requires_evidence=False,
    run=run,
)
