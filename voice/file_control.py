"""NEXA file operations restricted to user-owned folders. No delete or overwrite."""
from __future__ import annotations

import os
import re
from pathlib import Path


BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(1, 10)],
                    *[f"LPT{i}" for i in range(1, 10)]}
BLOCKED_SUFFIXES = {".exe", ".bat", ".cmd", ".ps1", ".com", ".scr", ".lnk", ".msi", ".vbs", ".wsf"}


PROJECT_INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="site-header">
    <h1>{title}</h1>
  </header>
  <main>
    <p id="message">Welcome to {title}.</p>
    <button id="action-btn">Click me</button>
  </main>
  <script src="script.js"></script>
</body>
</html>
"""

PROJECT_STYLE_CSS = """* {
  box-sizing: border-box;
  margin: 0;
  padding: 0;
}

body {
  font-family: "Segoe UI", Arial, sans-serif;
  min-height: 100vh;
  background: #0b0d1f;
  color: #f3f0ff;
}

.site-header {
  padding: 24px;
  text-align: center;
}

main {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 16px;
  padding: 40px 20px;
}

button {
  padding: 12px 24px;
  border: none;
  border-radius: 10px;
  background: #7b5cff;
  color: white;
  font-size: 16px;
  cursor: pointer;
}

button:hover {
  background: #9477ff;
}
"""

PROJECT_SCRIPT_JS = """const button = document.getElementById("action-btn");
const message = document.getElementById("message");

button.addEventListener("click", async () => {
  message.textContent = "Loading...";
  try {
    const response = await fetch("/api/health");
    const data = await response.json();
    message.textContent = "Backend says: " + data.status;
  } catch (error) {
    message.textContent = "Could not reach the backend.";
  }
});
"""

PROJECT_PACKAGE_JSON = """{{
  "name": "{package}",
  "version": "1.0.0",
  "private": true,
  "main": "server.js",
  "scripts": {{
    "start": "node server.js"
  }},
  "dependencies": {{
    "express": "^4.19.2"
  }}
}}
"""

PROJECT_SERVER_JS = """const express = require("express");
const path = require("path");

const app = express();
const PORT = process.env.PORT || 3000;

app.use(express.json());

// Serve the frontend folder as the website.
app.use(express.static(path.join(__dirname, "..", "frontend")));

app.get("/api/health", (req, res) => {
  res.json({ status: "ok" });
});

app.listen(PORT, () => {
  console.log("Server running at http://localhost:" + PORT);
});
"""

PROJECT_README = """# {title}

## Structure
- frontend/ - the website (HTML, CSS, JavaScript)
- backend/ - the Node.js server (Express)

## Run
1. Open the backend folder in a terminal.
2. Run: npm install
3. Run: npm start
4. Open http://localhost:3000 in your browser.
"""


class FileController:
    def __init__(self):
        home = Path.home()
        onedrive = Path(os.environ.get("OneDrive", "")) if os.environ.get("OneDrive") else None
        self.roots = {}
        for label in ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos"):
            standard = home / label
            redirected = onedrive / label if onedrive else None
            self.roots[label.lower()] = redirected if redirected and redirected.is_dir() and not standard.is_dir() else standard
        self.roots["workspace"] = Path(__file__).resolve().parent.parent / "workspace"

    def _clean_name(self, value: str, *, file=False) -> str:
        name = value.strip().strip('"\'').strip().rstrip(". ")
        if not name or len(name) > 100 or name in {".", ".."} or BAD_CHARS.search(name):
            raise ValueError("That name is not valid. Use letters, numbers, spaces, dots or hyphens.")
        if name.split(".")[0].upper() in WINDOWS_RESERVED or name.startswith("."):
            raise ValueError("That Windows file/folder name is not allowed.")
        if file and Path(name).suffix.lower() in BLOCKED_SUFFIXES:
            raise ValueError("Creating executable or shortcut files by voice is disabled for safety.")
        return name

    def _safe(self, path: Path) -> Path:
        resolved = path.resolve(strict=False)
        if any(resolved == root.resolve(strict=False) or root.resolve(strict=False) in resolved.parents
               for root in self.roots.values()):
            return resolved
        raise ValueError("That location is outside the approved folders.")

    def _folder(self, place: str | None) -> Path:
        if not place:
            return self._safe(self.roots["desktop"])
        term = place.strip().strip('"\'').lower()
        term = re.sub(r"^(?:my|the)\s+(?=(?:desktop|documents|downloads|pictures|music|videos|workspace)\b)", "", term)
        term = re.sub(r"\s+(?:folder|directory)$", "", term)
        # The entire D: drive is not implicitly approved. Ask for workspace explicitly.
        if term in {"d drive", "d: drive", "c drive", "c: drive"}:
            raise ValueError("For safety, create files in Desktop, Documents, Downloads, or NEXA workspace instead of an entire drive.")
        if term in self.roots:
            return self._safe(self.roots[term])
        # Subfolders must be found uniquely under the approved roots.
        matches = []
        for root in self.roots.values():
            if root.is_dir():
                for child in root.iterdir():
                    if child.is_dir() and child.name.lower() == term:
                        matches.append(child)
        if len(matches) == 1:
            return self._safe(matches[0])
        if len(matches) > 1:
            raise ValueError(f"There are multiple folders named {place}. Specify Desktop or Documents.")
        raise ValueError(f"I couldn't find the folder {place}. Tell me its parent folder first.")

    def create_folder(self, name: str, place: str | None = None) -> str:
        name = self._clean_name(name)
        parent = self._folder(place)
        parent.mkdir(parents=True, exist_ok=True)
        target = self._safe(parent / name)
        if target.exists():
            return f"A folder named {name} already exists in {parent.name}."
        target.mkdir(exist_ok=False)
        return f"Created folder {name} in {parent.name}."

    def create_project(self, name: str, place: str | None = None) -> str:
        """Create <name>/ with frontend/ and backend/ starter files."""
        name = self._clean_name(name)
        parent = self._folder(place)
        parent.mkdir(parents=True, exist_ok=True)
        return self.create_project_at(name, self._safe(parent), label=parent.name)

    def create_project_at(self, name: str, parent: Path, label: str | None = None) -> str:
        """Scaffold a project inside an already-approved parent folder."""
        name = self._clean_name(name)
        label = label or parent.name
        root = parent / name
        if root.exists():
            return f"A folder named {name} already exists in {label}. I won't overwrite it."

        files = {
            "frontend/index.html": PROJECT_INDEX_HTML.format(title=name),
            "frontend/style.css": PROJECT_STYLE_CSS,
            "frontend/script.js": PROJECT_SCRIPT_JS,
            "backend/package.json": PROJECT_PACKAGE_JSON.format(package=re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-") or "app"),
            "backend/server.js": PROJECT_SERVER_JS,
            "README.md": PROJECT_README.format(title=name),
        }
        root.mkdir(parents=True, exist_ok=False)
        for rel, text in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return (
            f"Created project {name} in {label} with a frontend and backend. "
            "To run the backend: open backend, run npm install, then npm start."
        )

    def create_file(self, name: str, place: str | None = None) -> str:
        name = self._clean_name(name, file=True)
        parent = self._folder(place)
        parent.mkdir(parents=True, exist_ok=True)
        target = self._safe(parent / name)
        if target.exists():
            return f"{name} already exists. I won't overwrite it."
        try:
            with target.open("x", encoding="utf-8"):
                pass
        except FileExistsError:
            return f"{name} already exists. I won't overwrite it."
        return f"Created {name} in {parent.name}."

    def write_text(self, content: str, filename: str, place: str | None = None, *, append=False) -> str:
        name = self._clean_name(filename, file=True)
        if len(content) > 10000:
            raise ValueError("That text is too long to write in one voice command.")
        parent = self._folder(place)
        target = self._safe(parent / name)
        if not target.is_file():
            raise ValueError(f"I couldn't find {name}. Create it first.")
        if target.stat().st_size > 0 and not append:
            raise ValueError(f"{name} already contains text. Say append instead to preserve it.")
        with target.open("a", encoding="utf-8") as handle:
            handle.write(content + "\n")
        return f"{'Appended to' if append else 'Wrote to'} {name}."

    def open_folder(self, place: str | None = None) -> str:
        parent = self._folder(place)
        if not parent.is_dir():
            raise ValueError(f"Folder {parent.name} does not exist yet.")
        if os.name != "nt":
            raise ValueError("Opening File Explorer is only supported on Windows.")
        os.startfile(str(parent))
        return f"Opened {parent.name}."

    def rename_folder(self, old: str, new: str, place: str | None = None) -> str:
        new = self._clean_name(new)
        old = self._clean_name(old)
        # Only allow renaming immediate child folders of approved roots.
        root = self._folder(place)
        source = self._safe(root / old)
        if not source.is_dir():
            raise ValueError(f"I couldn't find {old} in {root.name}.")
        dest = self._safe(root / new)
        if dest.exists():
            raise ValueError(f"{new} already exists. I won't overwrite it.")
        source.rename(dest)
        return f"Renamed {old} to {new}."
