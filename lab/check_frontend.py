"""Validate the browser module without fetching frontend packages."""
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

page = Path("quitoconecta/index.html").read_text(encoding="utf-8")
module = re.search(r'<script type="module">(.*?)</script>', page, re.S)
if module is None:
    raise SystemExit("Frontend module not found")
with TemporaryDirectory() as directory:
    path = Path(directory) / "quitoconecta.mjs"
    path.write_text(module[1], encoding="utf-8")
    subprocess.run(["node", "--check", str(path)], check=True)
