# webfox GTK IM module for webOS's on-screen keyboard (LG text_model protocol).
# Cross-built like the GTK stack: meson setup ... --cross-file build/webos-cross.ini (tools/build-webos-im.sh)
project('webfox-im-webos', 'c', version: '0.1.0', license: 'MPL-2.0', default_options: ['c_std=gnu11'])

gtk = dependency('gtk+-3.0')
gtk_wayland = dependency('gtk+-wayland-3.0')
wayland_client = dependency('wayland-client')
dl = meson.get_compiler('c').find_library('dl', required: false)
scanner = find_program('wayland-scanner', native: true)

proto_h = custom_target('text-client-protocol.h', input: 'text.xml', output: 'text-client-protocol.h',
                        command: [scanner, 'client-header', '@INPUT@', '@OUTPUT@'])
proto_c = custom_target('text-protocol.c', input: 'text.xml', output: 'text-protocol.c',
                        command: [scanner, 'private-code', '@INPUT@', '@OUTPUT@'])

shared_module('im-webos', 'imwebos.c', proto_h, proto_c,
              c_args: ['-I' + meson.current_source_dir() / '..' / '..' / 'patches' / 'gtk'],
              dependencies: [gtk, gtk_wayland, wayland_client, dl],
              install: true, install_dir: get_option('libdir') / 'gtk-3.0' / '3.0.0' / 'immodules')
