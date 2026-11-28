with open("src/shrp/core/engine.py", "r", encoding="utf-8") as f:
    content = f.read()

old_code = """        if "tasks" in self._components:
            with contextlib.suppress(Exception):
                self._components["tasks"].stop_accepting()"""

new_code = """        if "tasks" in self._components:
            try:
                self._components["tasks"].stop_accepting()
            except Exception as e:
                logger.warning("stop_accepting failed: %s", e)
                errors.append(f"Shutdown failed: stop_accepting: {e}")"""

content = content.replace(old_code, new_code)

if "import contextlib" in content and "contextlib." not in content:
    content = content.replace("import contextlib\n", "")

with open("src/shrp/core/engine.py", "w", encoding="utf-8") as f:
    f.write(content)

print("Done")
