# Contributing to webfox

Thanks for your interest! webfox is in early development, so the most useful contributions right now are:

- **Testing on other TVs**: run the spikes in `spikes/` on your webOS TV (Developer Mode is enough) and report
  model, webOS version and the log files they write to `/tmp`.
- **Compositor knowledge**: anything about LG's `wl_webos_shell`, surface groups and input on different webOS versions.
- **Gecko widget work**: the Wayland "direct surface" mode for compositors without `wl_subcompositor`.

## Ground rules

- Keep personal data out of the repo: no IP addresses, device names, keys or dev-mode tokens.
  Machine-specific settings belong in `.envrc.local` (git-ignored).
- Nothing system-wide: tools go into `.tools/` via `tools/setup.sh`; if you need a new tool, add it there.
- Patches to upstream projects live in `patches/<project>/` and are generated reproducibly where possible
  (see `patches/gtk/make-patch.py`).
- Never use Firefox branding (name, logo) for builds — Mozilla's trademark policy does not allow it for modified builds.
- By contributing you agree that your code is licensed under MPL-2.0 (patches to LGPL projects under their license).
