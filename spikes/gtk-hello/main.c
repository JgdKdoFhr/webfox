/* Milestone 3 spike: a GTK3 window on webOS via the patched GDK (wl_shell + wl_webos_shell). Logs to /tmp/gtkhello.log.
 * Exits on its own after 60 s (or when the button is pressed / the window is closed). */
#include <gtk/gtk.h>
#include <gdk/gdkwayland.h>
#include <libgen.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <execinfo.h>
#include <signal.h>

static FILE *logf_;
/* crash diagnostics: write a backtrace into the log (symbols need unstripped binaries) */
static void on_crash(int sig) {
  void *bt[64]; int n = backtrace(bt, 64);
  fprintf(logf_, "CRASH signal %d, backtrace:\n", sig); fflush(logf_);
  backtrace_symbols_fd(bt, n, fileno(logf_));
  signal(sig, SIG_DFL); raise(sig);
}
static void logmsg(const char *fmt, ...) {
  va_list ap; va_start(ap, fmt); vfprintf(logf_, fmt, ap); va_end(ap);
  fputc('\n', logf_); fflush(logf_);
}
static void log_handler(const gchar *domain, GLogLevelFlags lvl, const gchar *msg, gpointer d) {
  logmsg("[glib %s %d] %s", domain ? domain : "-", lvl, msg);
}

static void on_clicked(GtkButton *b, gpointer label) {
  logmsg("button clicked");
  gtk_label_set_text(GTK_LABEL(label), "Button clicked, closing ...");
  g_timeout_add(1500, (GSourceFunc)gtk_main_quit, NULL);
}
static gboolean on_map(GtkWidget *w, GdkEvent *e, gpointer d) {
  GtkAllocation a; gtk_widget_get_allocation(w, &a);
  GdkWindow *gw = gtk_widget_get_window(w);
  logmsg("mapped: %dx%d, fullscreen=%d, backend=%s", a.width, a.height,
         (gdk_window_get_state(gw) & GDK_WINDOW_STATE_FULLSCREEN) != 0,
         GDK_IS_WAYLAND_DISPLAY(gdk_window_get_display(gw)) ? "wayland" : "other");
  return FALSE;
}
static gboolean on_key(GtkWidget *w, GdkEventKey *e, gpointer d) {
  logmsg("key press: keyval=0x%x (%s) hw=%d", e->keyval, gdk_keyval_name(e->keyval) ? gdk_keyval_name(e->keyval) : "?",
         e->hardware_keycode);
  return FALSE;
}
static gboolean on_configure(GtkWidget *w, GdkEventConfigure *e, gpointer d) {
  logmsg("configure-event %dx%d", e->width, e->height);
  return FALSE;
}
static gboolean on_draw(GtkWidget *w, cairo_t *cr, gpointer d) {
  static int n; if (n++ < 3) logmsg("draw #%d", n);
  return FALSE;
}
static gboolean quit_timeout(gpointer d) { logmsg("timeout, quitting"); gtk_main_quit(); return FALSE; }

int main(int argc, char **argv) {
  logf_ = fopen("/tmp/gtkhello.log", "w"); if (!logf_) logf_ = stderr;
  signal(SIGSEGV, on_crash); signal(SIGABRT, on_crash); signal(SIGBUS, on_crash); signal(SIGILL, on_crash);

  /* runtime data shipped in the IPK, located relative to the executable */
  char exe[PATH_MAX] = {0}, base[PATH_MAX];
  if (readlink("/proc/self/exe", exe, sizeof exe - 1) > 0) {
    snprintf(base, sizeof base, "%s/..", dirname(exe));
    char p[PATH_MAX];
    snprintf(p, sizeof p, "%s/share/glib-2.0/schemas", base); setenv("GSETTINGS_SCHEMA_DIR", p, 1);
    snprintf(p, sizeof p, "%s/share", base); setenv("XDG_DATA_DIRS", p, 1);
    /* on-screen keyboard: GTK IM module "webos" shipped in lib/gtk-3.0/, registered via a cache file in /tmp */
    char mod[PATH_MAX], cache[PATH_MAX];
    snprintf(mod, sizeof mod, "%s/lib/gtk-3.0/3.0.0/immodules/libim-webos.so", base);
    snprintf(cache, sizeof cache, "/tmp/%s-immodules.cache", getenv("APPID") ? getenv("APPID") : "gtkhello");
    FILE *f = fopen(cache, "w");
    if (f) {
      fprintf(f, "\"%s\"\n\"webos\" \"webOS on-screen keyboard\" \"webfox\" \"\" \"*\"\n\n", mod);
      fclose(f);
      setenv("GTK_IM_MODULE_FILE", cache, 1);
      setenv("GTK_IM_MODULE", "webos", 1);
    }
    setenv("WEBFOX_IM_DEBUG", "1", 1);
  }
  setenv("GDK_BACKEND", "wayland", 1);
  setenv("GSETTINGS_BACKEND", "memory", 1);   /* no dconf on the TV */
  setenv("G_MESSAGES_DEBUG", "Gdk webfox-im", 1);       /* log the webOS configure simulation */
  if (!getenv("XDG_RUNTIME_DIR")) setenv("XDG_RUNTIME_DIR", "/tmp/xdg", 1);
  logmsg("start APPID=%s exe=%s", getenv("APPID") ? getenv("APPID") : "-", exe);
  g_log_set_default_handler(log_handler, NULL);

  if (!gtk_init_check(&argc, &argv)) { logmsg("gtk_init failed"); return 1; }
  logmsg("gtk %d.%d.%d initialised", gtk_get_major_version(), gtk_get_minor_version(), gtk_get_micro_version());
  {
    GdkDisplay *dpy = gdk_display_get_default();
    GList *seats = gdk_display_list_seats(dpy);
    GdkSeat *seat = gdk_display_get_default_seat(dpy);
    GdkMonitor *mon = gdk_display_get_n_monitors(dpy) > 0 ? gdk_display_get_monitor(dpy, 0) : NULL;
    GdkRectangle geo = {0};
    if (mon) gdk_monitor_get_geometry(mon, &geo);
    logmsg("seats=%d default=%s keyboard=%s pointer=%s monitor=%dx%d",
           g_list_length(seats), seat ? "yes" : "no",
           seat && gdk_seat_get_keyboard(seat) ? "yes" : "no",
           seat && gdk_seat_get_pointer(seat) ? "yes" : "no", geo.width, geo.height);
    g_list_free(seats);
  }

  GtkCssProvider *css = gtk_css_provider_new();   /* dark + spacey, large for a TV */
  gtk_css_provider_load_from_data(css,
    "window { background: linear-gradient(160deg, #05070f, #1b1240 60%, #0b2a4a); }"
    "label { color: #e8ecff; font-size: 42px; }"
    "label.small { font-size: 24px; color: #9fb0ff; }"
    "button { font-size: 30px; padding: 18px 40px; }"
    "entry { font-size: 28px; min-width: 700px; }", -1, NULL);
  gtk_style_context_add_provider_for_screen(gdk_screen_get_default(), GTK_STYLE_PROVIDER(css),
                                            GTK_STYLE_PROVIDER_PRIORITY_APPLICATION);

  GtkWidget *win = gtk_window_new(GTK_WINDOW_TOPLEVEL);
  gtk_window_set_title(GTK_WINDOW(win), "webfox GTK test");
  GtkWidget *box = gtk_box_new(GTK_ORIENTATION_VERTICAL, 30);
  gtk_widget_set_halign(box, GTK_ALIGN_CENTER); gtk_widget_set_valign(box, GTK_ALIGN_CENTER);
  GtkWidget *label = gtk_label_new("webfox: GTK 3.24 runs on webOS");
  GtkWidget *small = gtk_label_new("wl_shell + wl_webos_shell, unrooted developer mode");
  gtk_style_context_add_class(gtk_widget_get_style_context(small), "small");
  GtkWidget *entry = gtk_entry_new(); gtk_entry_set_placeholder_text(GTK_ENTRY(entry), "text field");
  GtkWidget *button = gtk_button_new_with_label("Close");
  gtk_box_pack_start(GTK_BOX(box), label, FALSE, FALSE, 0);
  gtk_box_pack_start(GTK_BOX(box), small, FALSE, FALSE, 0);
  gtk_box_pack_start(GTK_BOX(box), entry, FALSE, FALSE, 0);
  gtk_box_pack_start(GTK_BOX(box), button, FALSE, FALSE, 0);
  gtk_container_add(GTK_CONTAINER(win), box);

  g_signal_connect(button, "clicked", G_CALLBACK(on_clicked), label);
  g_signal_connect(win, "map-event", G_CALLBACK(on_map), NULL);
  g_signal_connect(win, "draw", G_CALLBACK(on_draw), NULL);
  g_signal_connect(win, "key-press-event", G_CALLBACK(on_key), NULL);
  g_signal_connect(win, "configure-event", G_CALLBACK(on_configure), NULL);
  g_signal_connect(win, "destroy", G_CALLBACK(gtk_main_quit), NULL);
  gtk_widget_show_all(win);
  logmsg("shown");
  g_timeout_add_seconds(60, quit_timeout, NULL);
  gtk_main();
  logmsg("exit");
  return 0;
}
