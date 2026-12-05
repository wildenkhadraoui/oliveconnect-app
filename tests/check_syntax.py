from pathlib import Path

root = Path(__file__).resolve().parents[1]
files = sorted(root.rglob("*.py"))
for file in files:
    if "__pycache__" in file.parts:
        continue
    compile(file.read_text(encoding="utf-8"), str(file), "exec")
print(f"Python syntax OK: {len(files)} source files")
