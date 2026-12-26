import os
import shutil

file_path = "pipeline_orchestrator.py"
backup_path = "pipeline_orchestrator.py.bak"

if not os.path.exists(file_path):
    print(f"ERROR: {file_path} не найден!")
    exit(1)

shutil.copy(file_path, backup_path)
print(f"Бэкап создан: {backup_path}")

with open(file_path, "r", encoding="utf-8") as f:
    content = f.read()

# Жесткое правило для Исполнителя (Maker)
maker_rule = """
CRITICAL RULE FOR MAKER: If you create a Python file (.py), you MUST IMMEDIATELY execute it using the `run_python` tool to verify it works. Do not just write the file and stop. If you don't run it, the Checker will reject your work.
"""
# Жесткое правило для Контролера (Checker)
checker_rule = """
CRITICAL RULE FOR CHECKER: If the Maker created a Python file (.py), reading the code is NOT enough. You MUST use the `run_python` tool to execute it and verify the actual output. If you don't see the execution output, you MUST REJECT the step and demand the Maker to run it.
"""

# Ищем системные промпты и добавляем туда наши правила
# (Обычно они выглядят как переменные MAKER_PROMPT = "..." или CHECKER_PROMPT = "...")
if "CRITICAL RULE FOR MAKER" not in content:
    # Пытаемся найти переменную с промптом мейкера
    if 'MAKER_SYSTEM' in content:
        content = content.replace('MAKER_SYSTEM = """', 'MAKER_SYSTEM = """\n' + maker_rule)
    elif 'maker_prompt = """' in content:
        content = content.replace('maker_prompt = """', 'maker_prompt = """\n' + maker_rule)
    elif 'system_prompt = """' in content:
        content = content.replace('system_prompt = """', 'system_prompt = """\n' + maker_rule)

if "CRITICAL RULE FOR CHECKER" not in content:
    if 'CHECKER_SYSTEM' in content:
        content = content.replace('CHECKER_SYSTEM = """', 'CHECKER_SYSTEM = """\n' + checker_rule)
    elif 'checker_prompt = """' in content:
        content = content.replace('checker_prompt = """', 'checker_prompt = """\n' + checker_rule)

# Сохраняем
with open(file_path, "w", encoding="utf-8") as f:
    f.write(content)

print("SUCCESS: Промпты обновлены! Теперь модели будут обязаны запускать код.")