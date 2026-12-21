# CI/CD Pipeline (GitHub Actions)

PyXTerm includes automated Continuous Integration and Continuous Delivery workflows under `.github/workflows/`.

---

## Workflows

### 1. Continuous Integration (`.github/workflows/ci.yml`)

Triggered automatically on every `push` to `main` and every `pull_request` targeting `main` (and manually via `workflow_dispatch`):

- **Matrix**: Runs on `windows-latest` and `ubuntu-latest` across Python `3.11` and `3.13`.
- **Headless Qt**: On Linux runners, sets `QT_QPA_PLATFORM=offscreen` and installs minimal Qt/XCB system libraries so `pytest-qt` GUI tests run without a display server.
- **Verification**: Installs `requirements-dev.txt`, validates editable package installation (`pip install --no-deps -e .`), and runs the full `pytest` suite.

### 2. Continuous Delivery (`.github/workflows/release.yml`)

Triggered whenever a semantic version tag (`v*.*.*`, e.g., `v0.1.0`) is pushed (or manually via `workflow_dispatch`):

1. **Test Gate (`verify`)**: Runs the full `pytest` suite before packaging.
2. **Build (`build-and-publish`)**:
   - Builds standard Python distribution packages (`dist/*.whl` and `dist/*.tar.gz`) via `python -m build`.
   - Packages a standalone Windows executable (`dist/pyxterm.exe`) via PyInstaller.
3. **Publish**: When triggered by a `v*.*.*` tag, creates a GitHub Release with auto-generated release notes and attaches the `.whl`, `.tar.gz`, and `.exe` files.

---

## Recommended Git Workflow

1. Create a feature or fix branch from `main`:
   ```bash
   git checkout -b feat/sftp-browser
   ```
2. Run tests locally while developing:
   ```bash
   pytest
   ```
3. Push the branch and open a Pull Request to `main`. GitHub Actions runs CI across Windows and Linux automatically.
4. Merge only after all CI checks pass.
5. Tag a release when ready to distribute:
   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```
