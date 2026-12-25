# Open and edit your FYP in VS Code

The working prototype is an ordinary local Python/web project. VS Code opens these same files; no export or duplicate copy is required. Changes here also affect the project opened by your existing Desktop START_PROTOTYPE shortcut.

## Open the project

Double-click **OPEN_IN_VSCODE.cmd** or **Clinic_Receptionist.code-workspace** in this folder. You can also choose **File → Open Folder** in VS Code and select this project folder.

The project folder is:

`C:\Users\USER\Documents\Codex\2026-09-18\files-mentioned-by-the-user-proposal\outputs\Clinic_Receptionist_Prototype`

## Find the code

| File | Purpose |
| --- | --- |
| `app.py` | Local server and routes connecting the interface to Python |
| `engine.py` | Question routing and answer selection workflow |
| `clinic_data.json` | Active DermKlinik facts, policies, schedules and FAQ templates |
| `scenario.py` | Rendered FAQ values and relevance routes |
| `DERMKLINIK_EDIT_GUIDE.html` | How to revise clinic data and rebuild |
| `rag.py` | Retrieval, source checks and restricted Qwen answer selection |
| `voice.py` | Local Whisper speech recognition and optional online spoken replies |
| `appointments.py` | Mock appointment database and confirmation workflow |
| `static/index.html` | Page content and controls |
| `static/style.css` | Page appearance |
| `static/app.js` | Question submission, displayed answers and test export |
| `static/voice.js` | Microphone recording, transcript review and audio playback |
| `static/appointments.js` | Appointment interface |
| `clinic_data.json` | Approved fictional clinic information |
| `rag_config.json` | Retrieval settings |
| `exports/` | Your saved development results |

The `.venv` dependency folder is hidden from the VS Code Explorer to keep the code easy to browse. It still exists and is configured as the Python environment. Model files and test exports remain on disk.

## Run the prototype

In VS Code, choose **Terminal → Run Task → FYP: Start prototype**. Keep LM Studio running with Qwen and its server enabled for Qwen answer selection. The usual prototype address is **http://127.0.0.1:8766/#questions**.

If the current version is already running, the launcher opens its page. After Python code changes, export any unsaved browser test results, stop the prototype's existing server with Ctrl+C in its terminal, and run the task again. For HTML/CSS/JavaScript changes, save the file and refresh the page after exporting any results you need to keep.

Alternatively, open a VS Code terminal in the project folder and run:

```powershell
.\START_RECEPTIONIST.cmd
```

## Python editor support

Microsoft's Python extension (`ms-python.python`) provides Python navigation and interpreter selection. If you install or already have it, choose **Python: Select Interpreter** from the Command Palette and select **.venv\Scripts\python.exe** in this project. The workspace already sets that default path. The start task also runs through the existing project launcher without requiring the extension.

Use **Terminal → Run Task → FYP: Run software checks** when you need to check a code change. The tests are software checks; they do not replace your real-speaker and formal FYP evaluation.

You can edit and run the project in VS Code without keeping this chat open. This laptop's virtual environment currently uses the bundled Python runtime installed under your user profile, so keep that runtime available. Moving to another computer requires installing Python and running the RAG/voice setup scripts; copying source files alone does not include all installed models and dependencies.
