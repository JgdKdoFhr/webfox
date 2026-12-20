/* Milestone 3 spike: a GTK3 window on webOS via the patched GDK (wl_shell + wl_webos_shell). Logs to /tmp/gtkhello.log.
 * Exits on its own after 20 s (or when the button is pressed / the window is closed). */
#include <gtk/gtk.h>
#include <gdk/gdkwayland.h>
#include <libgen.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static FILE *logf_;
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
static gboolean on_draw(GtkWidget *w, cairo_t *cr, gpointer d) {
  static int n; if (n++ < 3) logmsg("draw #%d", n);
  return FALSE;
}
static gboolean quit_timeout(gpointer d) { logmsg("timeout, quitting"); gtk_main_quit(); return FALSE; }

int main(int argc, char **argv) {
  logf_ = fopen("/tmp/gtkhello.log", "w"); if (!logf_) logf_ = stderr;

  /* runtime data shipped in the IPK, located relative to the executable */
  char exe[PATH_MAX] = {0}, base[PATH_MAX];
  if (readlink("/proc/self/exe", exe, sizeof exe - 1) > 0) {
    snprintf(base, sizeof base, "%s/..", dirname(exe));
    char p[PATH_MAX];
    snprintf(p, sizeof p, "%s/share/glib-2.0/schemas", base); setenv("GSETTINGS_SCHEMA_DIR", p, 1);
    snprintf(p, sizeof p, "%s/share", base); setenv("XDG_DATA_DIRS", p, 1);
  }
  setenv("GDK_BACKEND", "wayland", 1);
  setenv("GSETTINGS_BACKEND", "memory", 1);   /* no dconf on the TV */
  if (!getenv("XDG_RUNTIME_DIR")) setenv("XDG_RUNTIME_DIR", "/tmp/xdg", 1);
  logmsg("start APPID=%s exe=%s", getenv("APPID") ? getenv("APPID") : "-", exe);
  g_log_set_default_handler(log_handler, NULL);

  if (!gtk_init_check(&argc, &argv)) { logmsg("gtk_init failed"); return 1; }
  logmsg("gtk %d.%d.%d initialised", gtk_get_major_version(), gtk_get_minor_version(), gtk_get_micro_version());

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
  g_signal_connect(win, "destroy", G_CALLBACK(gtk_main_quit), NULL);
  gtk_widget_show_all(win);
  logmsg("shown");
  g_timeout_add_seconds(20, quit_timeout, NULL);
  gtk_main();
  logmsg("exit");
  return 0;
}
