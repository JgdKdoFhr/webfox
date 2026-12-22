# AI use in webfox

webfox is built with substantial help from AI tools. This page says openly where, so that users, contributors and
distribution channels (such as the webOS Homebrew Channel) can judge the project with full information.

## Code and documentation

Most of webfox's own code was written by **Claude** (Anthropic), used through Claude Code, working on the
maintainer's instructions. This includes:

- the build and tooling scripts (`tools/`), the CI workflows and the Renovate configuration
- the cross-build setup (`mozconfigs/webos`, the sysroot and toolchain handling)
- the patches to upstream projects: the GDK webOS shell support (`patches/gtk/`) and the Gecko changes
  (`patches/firefox/`), such as the direct-surface mode for compositors without `wl_subcompositor`
- the webOS launcher (`webos/launcher/`), the on-screen keyboard module (`webos/im-module/`) and the test spikes
- webfox's browser-side code (`webos/chrome/`: tab limit and memory watchdog, the `webfox.cfg` settings), the GTK
  theme (`webos/gtk-theme/`) and the webfox browser theme (in `patches/firefox/`)
- most of the documentation, including this page

Every commit in this repository with AI-written content carries a `Co-Authored-By: Claude` trailer, so the history
shows exactly which changes were AI-assisted. The Firefox patch files themselves (`patches/firefox/*.patch`) carry no
such trailer, because the repository may only contain GitHub noreply e-mail addresses; the commit that adds or
changes a patch file carries it instead.

## Artwork

The logo, launcher icons and splash screen in `branding/` were generated with **Google Gemini** (image model
"Nano Banana"). The PNG files carry Google's invisible SynthID watermark, which we keep. Two of the SVG files had
markup errors and were repaired by hand (with Claude's help); the artwork itself is unchanged.

## What is not AI-generated

- Firefox / Gecko itself: webfox builds Mozilla's Firefox ESR source; only the patches in `patches/firefox/` are ours.
- GTK, glib, cairo, pango, harfbuzz, wayland and the other bundled libraries: upstream code, built unchanged except
  for the patches in `patches/`.
- LG's protocol definitions (`webos-shell.xml`, `text.xml`) and the webOS toolchain (openlgtv buildroot-nc4).
- Dependency updates proposed by Renovate (a rule-based bot, not AI).
- Screenshots (`docs/images/`): captured from the running browser, not generated.

## The human role

The maintainer decides what webfox should do and how, reviews the changes, and **tests every TV build on a real
TV** before it counts as working. AI-written code gets the same review and testing as any other code, and the
maintainer is responsible for everything that is merged and released. Nothing is released untested on real hardware.

## Contributions

AI-assisted contributions are welcome under the same conditions: say in the pull request which parts were
AI-assisted and with which tool, and test the change yourself (on a TV, if it affects the TV build). Unreviewed,
untested AI output will be closed. See [CONTRIBUTING.md](CONTRIBUTING.md).
