"""Паспорт сдачи: формальная проверка состава работы. Ничего не ломает и не оценивает —
только показывает, что на месте, а что ещё нет. Запуск: python scripts/passport.py"""
import ast
from pathlib import Path

ROOT = Path(__file__).parent.parent
MARKER = "Заполните эту страницу и удалите эту строку"


def filled(path: str) -> bool:
    file = ROOT / path
    return file.exists() and MARKER not in file.read_text(encoding="utf-8")


def active_tests(path: str) -> int:
    """Сколько тестов в файле не помечены пропуском."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    tests = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")]
    return sum(not any(ast.unparse(d).startswith("pytest.mark.skip") for d in node.decorator_list)
               for node in tests)


def contains(path: str, needle: str) -> bool:
    file = ROOT / path
    lines = [line for line in file.read_text(encoding="utf-8").splitlines() if not line.strip().startswith("#")]
    return needle in "\n".join(lines)


def section(title: str, rows: list) -> list:
    out = [f"### {title}", "", "| | Проверка |", "| --- | --- |"]
    out += [f"| {'✅' if ok else '⬜'} | {text} |" for text, ok in rows]
    return out + [""]


release = ["01-mvp", "02-acceptance", "03-tests", "04-access", "05-release-plan", "06-limits", "07-journal"]
om3 = [(f"Страница docs/03-release/{name}.md заполнена", filled(f"docs/03-release/{name}.md")) for name in release]
om3 += [
    ("В tests/test_my_scenario.py не меньше двух включённых тестов", active_tests("tests/test_my_scenario.py") >= 2),
    ("Тест доступа включён (tests/test_access.py)", active_tests("tests/test_access.py") >= 4),
    ("Тест таймаута включён (tests/test_fallback.py)", "TODO(OM3-INFRA)" not in (ROOT / "tests/test_fallback.py").read_text(encoding="utf-8")),
    ("PARTNER_TIMEOUT_MS есть в docker-compose.yml", contains("docker-compose.yml", "PARTNER_TIMEOUT_MS")),
    ("PARTNER_TIMEOUT_MS есть в .env.example", contains(".env.example", "PARTNER_TIMEOUT_MS")),
]
om4_pages = ["intro", "glossary", "04-operations/runbook", "04-operations/support", "04-operations/monitoring",
             "04-operations/raci", "04-operations/known-issues", "04-operations/changelog",
             "05-incident/postmortem", "05-incident/backlog", "05-incident/summary", "brief"]
om4 = [(f"Страница docs/{name}.md заполнена", filled(f"docs/{name}.md")) for name in om4_pages]
for folder in ("01-discovery", "02-solution"):
    pages = sorted((ROOT / "docs" / folder).glob("*.md"))
    om4.append((f"Раздел docs/{folder} заполнен", all(MARKER not in p.read_text(encoding="utf-8") for p in pages)))

print("\n".join(["## Паспорт сдачи", ""] + section("ОМ3", om3) + section("ОМ4", om4)))
