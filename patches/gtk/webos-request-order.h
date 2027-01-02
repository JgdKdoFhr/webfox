/* webfox: send LG's Wayland requests with the numbers this TV uses (#105).
 *
 * A Wayland request is a number: its place in the protocol file. LG has changed the order of text_model and
 * wl_webos_surface_group between webOS versions without a new interface version, so the numbers of one TV make another
 * one run a different request: 5 is focus_owner on webOS 4 and destroy in LG's files since 2020. The protocol files here
 * have webOS 4's order. This looks the requests up by name in the tables of the TV's own libwayland-webos-client.
 *
 * Use: include this before the client headers wayland-scanner made for LG's protocols, and #undef wl_proxy_marshal_flags
 * after them. Their requests all go through that function. Objects that the client creates get the TV's order; globals
 * (wl_registry_bind) keep the order of the protocol file.
 *
 * SPDX-License-Identifier: MPL-2.0
 */
#ifndef WEBOS_REQUEST_ORDER_H
#define WEBOS_REQUEST_ORDER_H

#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wayland-client.h>

#define WEBOS_ORDER_MAX 32

struct webos_order
{
  const struct wl_interface *ours;
  struct wl_interface tv;                       /* ours, with the requests in the TV's order */
  struct wl_message methods[WEBOS_ORDER_MAX];
  uint32_t opcode[WEBOS_ORDER_MAX];             /* our number -> the TV's */
};

/* the same arguments? Version digits don't matter */
static inline int
webos_order_same_args (const char *a, const char *b)
{
  for (;;)
    {
      while (*a >= '0' && *a <= '9') a++;
      while (*b >= '0' && *b <= '9') b++;
      if (*a != *b) return 0;
      if (!*a) return 1;
      a++, b++;
    }
}

static inline const struct wl_interface *
webos_order_tv_table (const char *name)
{
  static const char *const files[] = { "libwayland-webos-client.so.1", "libwayland-webos-client.so.0",
                                       "libwayland-webos-client.so" };
  static void *lib;
  static int tried;
  const struct wl_interface *tv;
  char symbol[96];

  for (unsigned i = 0; !tried && !lib && i < sizeof files / sizeof *files; i++)
    lib = dlopen (files[i], RTLD_LAZY | RTLD_LOCAL);
  tried = 1;
  if (!lib) return NULL;
  snprintf (symbol, sizeof symbol, "%s_interface", name);
  tv = dlsym (lib, symbol);
  return tv && tv->name && strcmp (tv->name, name) == 0 ? tv : NULL;
}

static inline void
webos_order_fill (struct webos_order *o, const struct wl_interface *ours)
{
  const struct wl_interface *tv = webos_order_tv_table (ours->name);
  int moved = 0;

  o->ours = ours;
  o->tv = *ours;
  for (int i = 0; i < WEBOS_ORDER_MAX; i++) o->opcode[i] = i;
  if (!tv || tv->method_count > WEBOS_ORDER_MAX || ours->method_count > WEBOS_ORDER_MAX)
    {
      fprintf (stderr, "[webfox] %s: no request table on this TV, using webOS 4's order\n", ours->name);
      return;
    }
  for (int j = 0; j < tv->method_count; j++) o->methods[j] = tv->methods[j];
  for (int i = 0; i < ours->method_count; i++)
    {
      int j = 0;
      while (j < tv->method_count && strcmp (tv->methods[j].name, ours->methods[i].name) != 0) j++;
      if (j == tv->method_count || !webos_order_same_args (tv->methods[j].signature, ours->methods[i].signature))
        {
          fprintf (stderr, "[webfox] %s.%s is missing or different on this TV, using webOS 4's order\n", ours->name,
                   ours->methods[i].name);
          for (int k = 0; k < WEBOS_ORDER_MAX; k++) o->opcode[k] = k;
          return;
        }
      o->opcode[i] = j;
      o->methods[j] = ours->methods[i];
      moved += i != j;
    }
  o->tv.method_count = tv->method_count;
  o->tv.methods = o->methods;
  fprintf (stderr, "[webfox] %s: requests in the TV's order, %d of %d differ from webOS 4\n", ours->name, moved,
           ours->method_count);
}

/* the entry for an interface of ours; with only a name: NULL if there is none yet */
static inline struct webos_order *
webos_order_get (const struct wl_interface *ours, const char *name)
{
  static struct webos_order all[8];
  for (unsigned i = 0; i < sizeof all / sizeof *all; i++)
    {
      if (all[i].ours && strcmp (all[i].ours->name, name) == 0) return &all[i];
      if (!all[i].ours)
        {
          if (ours) webos_order_fill (&all[i], ours);
          return ours ? &all[i] : NULL;
        }
    }
  return NULL;
}

static inline const struct wl_interface *
webos_order_interface (const struct wl_interface *ours)
{
  struct webos_order *o = ours ? webos_order_get (ours, ours->name) : NULL;
  return o ? &o->tv : ours;
}

static inline uint32_t
webos_order_opcode (struct wl_proxy *proxy, uint32_t opcode)
{
  struct webos_order *o = webos_order_get (NULL, wl_proxy_get_class (proxy));
  return o && opcode < WEBOS_ORDER_MAX ? o->opcode[opcode] : opcode;
}

#endif

/* outside the guard: each group of includes defines and undefines it */
#define wl_proxy_marshal_flags(proxy, opcode, interface, ...) \
  wl_proxy_marshal_flags ((proxy), webos_order_opcode ((proxy), (opcode)), webos_order_interface (interface), __VA_ARGS__)
