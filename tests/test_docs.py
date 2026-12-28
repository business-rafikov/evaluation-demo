"""Tests that the documentation is complete and matches the code."""

import ast
import re
from pathlib import Path

SOURCE = Path("src/evaluator")


def test_class_diagrams_show_every_public_class_with_its_file() -> None:
    code = {
        (node.name, path.relative_to(SOURCE).as_posix())
        for path in SOURCE.rglob("*.py")
        for node in ast.parse(path.read_text(encoding="utf-8")).body
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_")
    }
    text = Path("claude/main/diagram.md").read_text(encoding="utf-8")
    text = text.split("# Classes of the service", 1)[1]
    boxes = re.findall(r'\w\["(\w+)<br>([\w/]+\.py)"\]', text)
    errors = re.findall(r"^\| `(\w+)` \| `([\w/]+\.py)` \|", text, re.MULTILINE)
    assert set(boxes + errors) == code


def test_the_list_links_to_every_diagram() -> None:
    page = Path("claude/main/diagram-list.md")
    links = {
        ((page.parent / target).resolve(), anchor)
        for target, anchor in re.findall(r"\]\(([^)#]+)#([^)]+)\)", page.read_text("utf-8"))
    }
    for path in [Path("README.md"), *Path("claude").rglob("*.md")]:
        heading = ""
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("#"):
                heading = re.sub(r"[^\w\- ]", "", line.lower()).strip().replace(" ", "-")
            if line.startswith("```mermaid"):
                assert (path.resolve(), heading) in links


def test_the_navigator_links_to_every_document() -> None:
    text = Path("CLAUDE.md").read_text(encoding="utf-8").split("## Navigator", 1)[1]
    links = set(re.findall(r"^\| \[[^\]]+\]\(([^)]+)\) \|", text, re.MULTILINE))
    documents = {path.as_posix() for path in Path("claude").rglob("*.md")}
    assert links == documents | {"README.md"}
