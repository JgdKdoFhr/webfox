#!/usr/bin/env python3
"""Test that LG's Wayland requests go out with the numbers of the TV (patches/gtk/webos-request-order.h, #105).

    direnv exec . tools/request-order-test.py

Needs gcc and the webOS sysroot (tools/build-webos-deps.sh), no TV. The TV's libwayland-webos-client is played by a
library made from our protocol files with the requests in another order: webOS 4's, LG's since 2020, none at all, and one
where a request is missing. The client code is the one wayland-scanner makes for the real modules; what it writes to
the socket is decoded with the order of that TV.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCANNER = f"{ROOT}/.tools/bin/wayland-scanner"
XML = {"wl_webos_surface_group": f"{ROOT}/patches/gtk/webos-surface-group.xml", "text_model": f"{ROOT}/webos/im-module/text.xml"}
# github.com/webosose/webos-wayland-extensions, d717f569bc (January 2020) and later
LG_2020 = {
    "wl_webos_surface_group": "create_layer attach attach_anonymous allow_anonymous_layers detach destroy focus_owner focus_layer commit_key_index",
    "text_model": "set_surrounding_text activate deactivate reset set_cursor_rectangle set_content_type invoke_action commit show_input_panel "
                  "hide_input_panel set_max_text_length set_platform_data set_enter_key_type set_input_panel_rect reset_input_panel_rect"}
NEW = {"commit_key_index": "u", "set_input_panel_rect": "iiuu", "reset_input_panel_rect": ""}   # not in our files
TYPE = {"u": "uint", "i": "int"}

CLIENT = r"""
#define _GNU_SOURCE
#include <sys/socket.h>
#include <unistd.h>
#include "webos-request-order.h"
#include "text.h"
#include "group.h"
#undef wl_proxy_marshal_flags
static int s[2];
static struct wl_display *d;
static void sent (const char *what)
{
  unsigned b[256]; long n;
  wl_display_flush (d);
  n = recv (s[1], b, sizeof b, MSG_DONTWAIT);
  for (long at = 0; n > 0 && at < n / 4; at += (b[at + 1] >> 16) / 4) printf ("%s %u %u\n", what, b[at + 1] & 0xffff, b[at + 1] >> 16);
}
int main (void)
{
  struct wl_registry *r; struct wl_compositor *c; struct wl_surface *w; struct text_model *t; struct wl_webos_surface_group *g;
  if (socketpair (AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, s) || !(d = wl_display_connect_to_fd (s[0]))) return 1;
  r = wl_display_get_registry (d);
  c = wl_registry_bind (r, 1, &wl_compositor_interface, 1);
  w = wl_compositor_create_surface (c);
  t = text_model_factory_create_text_model (wl_registry_bind (r, 2, &text_model_factory_interface, 1));
  g = wl_webos_surface_group_compositor_create_surface_group (wl_registry_bind (r, 3, &wl_webos_surface_group_compositor_interface, 1), w, "test");
  sent ("-");
  text_model_show_input_panel (t); sent ("text_model show_input_panel");
  text_model_hide_input_panel (t); sent ("text_model hide_input_panel");
  text_model_commit (t); sent ("text_model commit");
  text_model_reset (t, 1); sent ("text_model reset");
  wl_webos_surface_group_allow_anonymous_layers (g, 1); sent ("wl_webos_surface_group allow_anonymous_layers");
  wl_webos_surface_group_attach_anonymous (g, w, 2); sent ("wl_webos_surface_group attach_anonymous");
  wl_webos_surface_group_focus_owner (g); sent ("wl_webos_surface_group focus_owner");
  wl_webos_surface_group_focus_layer (g, "abc"); sent ("wl_webos_surface_group focus_layer");
  wl_webos_surface_group_detach (g, w); sent ("wl_webos_surface_group detach");
  wl_webos_surface_group_destroy (g); sent ("wl_webos_surface_group destroy");
  return 0;
}
"""
SIZE = {"show_input_panel": 8, "hide_input_panel": 8, "commit": 8, "reset": 12, "allow_anonymous_layers": 12, "attach_anonymous": 16,
        "focus_owner": 8, "focus_layer": 16, "detach": 12, "destroy": 8}
failed = 0


def check(name, ok, info=""):
    global failed
    failed += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}{'' if ok else f'   {info}'}")


def requests(xml, interface):
    """(text before the requests, {name: xml of the request}, text after) of an interface"""
    a = xml.index(f'<interface name="{interface}"')
    b = xml.index("</interface>", a)
    found = re.findall(r'<request name="(\w+)".*?</request>', xml[a:b], re.S)
    parts = {m.group(1): m.group(0) for m in re.finditer(r'<request name="(\w+)".*?</request>', xml[a:b], re.S)}
    assert found == list(parts)
    rest = re.sub(r'<request name="(\w+)".*?</request>', "", xml[a:b], flags=re.S)
    head, tail = rest.split(">", 1)
    return xml[:a] + head + ">", parts, tail + xml[b:]


def reorder(interface, order):
    with open(XML[interface]) as f:
        head, parts, tail = requests(f.read(), interface)
    for name in order:
        if name not in parts:
            args = "".join(f'<arg name="a{i}" type="{TYPE[t]}"/>' for i, t in enumerate(NEW[name]))
            parts[name] = f'<request name="{name}">{args}</request>'
    return head + "".join(parts[n] for n in order) + tail


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw).stdout


def main():
    tmp = tempfile.mkdtemp(prefix="request-order-")
    # the sysroot's headers fit the host's compiler: they only use fixed-size types
    inc = f"{tmp}/include"
    os.mkdir(inc)
    for h in os.listdir(f"{ROOT}/build/webos-sysroot/usr/include"):
        if h.startswith("wayland-") and h.endswith(".h"):
            shutil.copy(f"{ROOT}/build/webos-sysroot/usr/include/{h}", inc)
    for xml, name in ((XML["text_model"], "text"), (XML["wl_webos_surface_group"], "group")):
        run(SCANNER, "client-header", xml, f"{tmp}/{name}.h")
        run(SCANNER, "private-code", xml, f"{tmp}/{name}.c")
    with open(f"{tmp}/client.c", "w") as f:
        f.write(CLIENT)
    run("gcc", "-Wall", "-Werror", "-Wno-unused-function", "-I", tmp, "-I", inc, "-I", f"{ROOT}/patches/gtk", f"{tmp}/client.c", f"{tmp}/text.c",
        f"{tmp}/group.c", "-o", f"{tmp}/client", "-l:libwayland-client.so.0", "-ldl")

    ours = {}
    for i, path in XML.items():
        with open(path) as f:
            ours[i] = list(requests(f.read(), i)[1])
    check("LG's lists have all our requests", all(set(ours[i]) <= set(LG_2020[i].split()) for i in ours),
          {i: set(ours[i]) - set(LG_2020[i].split()) for i in ours})
    without = {i: [n for n in LG_2020[i].split() if n not in ("focus_layer", "set_platform_data")] for i in ours}
    tvs = {"webOS 4": (ours, ours), "LG since 2020": ({i: LG_2020[i].split() for i in ours},) * 2,
           "no library": (None, ours), "a request is missing": (without, ours)}
    for tv, (order, expect) in tvs.items():
        lib = f"{tmp}/{tv.replace(' ', '-')}"
        os.mkdir(lib)
        if order:
            code = []
            for i in order:
                with open(f"{lib}/{i}.xml", "w") as f:
                    f.write(reorder(i, order[i]))
                run(SCANNER, "public-code", f"{lib}/{i}.xml", f"{lib}/{i}.c")
                code.append(f"{lib}/{i}.c")
            run("gcc", "-shared", "-fPIC", "-I", inc, *code, "-o", f"{lib}/libwayland-webos-client.so.1", "-l:libwayland-client.so.0")
        p = subprocess.run([f"{tmp}/client"], env=dict(os.environ, LD_LIBRARY_PATH=lib), capture_output=True, text=True)
        check(f"{tv}: the client runs", p.returncode == 0, p.stderr)
        lines = [x.split() for x in p.stdout.splitlines() if not x.startswith("-")]
        check(f"{tv}: every request goes out", len(lines) == len(SIZE), lines)
        for interface, name, opcode, size in lines:
            got = expect[interface][int(opcode)]
            check(f"{tv}: {interface}.{name} = {opcode}", got == name and int(size) == SIZE[name], f"the TV runs {got}, {size} bytes")
        said = p.stderr.count("no request table") if tv == "no library" else \
            p.stderr.count("is missing") if order is without else p.stderr.count("requests in the TV's order")
        check(f"{tv}: the log says so", said == 2, p.stderr)
    shutil.rmtree(tmp)
    print("all passed" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
