# Design System & Asset Registry (`DESIGN.md`)

> Single source of truth for visual tokens, brand assets, propagation targets, and protected/approved files in **`dizionario_2011` (Mestolo 2011)**.

## Design Tokens (Current Location)
- Tokens are currently defined in `:root` at the top of **`app/ui/styles.css`** (`--bg-paper`, `--bg-paper-deep`, `--bg-grad`, `--card`, `--text`, `--muted`, `--ink-teal`, `--accent-primary`, etc.) — see `docs/EXCEPTIONS.md` (`EXC-003`).
- Extraction into `theme/tokens.css` and creation of `scripts/sync_assets.py` are deferred to a future refactor.
- New panels, modals, buttons, and states must reuse the existing CSS variables, risograph paper aesthetic, `Amatic SC` display font, border radii, and spacing.

## Asset Registry & Propagation Map

| Asset Path | Purpose | Used By / Build Target | Status |
| :--- | :--- | :--- | :--- |
| `app/ui/styles.css` | Main UI stylesheet and current `:root` CSS tokens | `app/ui/index.html`, PyInstaller (`--add-data app/ui`) | Active (Protected palette) |
| `app/ui/riso-bg.jpg` | Risograph paper background illustration | `app/ui/styles.css` (`body::before`), PyInstaller | Approved / Protected |
| `app/ui/export-watermark.png` | Watermark for exported documents | `app/exporter.py` (PDF/DOCX exports), PyInstaller | Approved / Protected |
| `app/ui/AmaticSC-Bold.ttf` | Display font for app header (`Mestolo 2011`) | `app/ui/styles.css`, `app/exporter.py`, PyInstaller | Approved / Protected |
| `assets/icon.png` | Master stable app icon (PNG) | PyInstaller (`--add-data assets/icon.png`), UI/packaging | Approved / Protected |
| `assets/icon.ico` | Stable Windows executable & installer icon | `.github/workflows/build.yml` (PyInstaller + Inno Setup) | Approved / Protected |
| `assets/icon.icns` | Stable macOS arm64 app icon | `.github/workflows/build.yml` (PyInstaller macOS `.dmg`) | Approved / Protected |
| `assets/icon-beta.png` | Master Beta app icon with `β` badge (PNG) | PyInstaller (`--add-data assets/icon-beta.png`) | Approved / Protected |
| `assets/icon-beta.ico` | Beta Windows executable & installer icon | `.github/workflows/build.yml` (Windows-only Beta, `EXC-001`) | Approved / Protected |

## Protected / Approved Assets
> Assets listed here **must not** be overwritten or regenerated without explicit user confirmation.

- `app/ui/riso-bg.jpg`
- `app/ui/export-watermark.png`
- `app/ui/AmaticSC-Bold.ttf`
- `assets/icon.png`, `assets/icon.ico`, `assets/icon.icns`
- `assets/icon-beta.png`, `assets/icon-beta.ico`
