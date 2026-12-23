#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <execinfo.h>

static FILE *out(void) {
  const char *p = getenv("SHIM_LOG");
  return p ? fopen(p, "a") : NULL;
}

int gdk_x11_screen_supports_net_wm_hint(void *screen, void *atom) {
  static int (*real)(void *, void *);
  if (!real) real = dlsym(RTLD_NEXT, __func__);
  char *(*name)(void *) = dlsym(RTLD_DEFAULT, "gdk_atom_name");
  int v = real(screen, atom);
  FILE *f = out();
  if (f) { fprintf(f, "SHIM pid=%d hint %s -> %d\n", (int)getpid(), name(atom), v); fclose(f); }
  return v;
}

void gtk_window_maximize(void *window) {
  static void (*real)(void *);
  if (!real) real = dlsym(RTLD_NEXT, __func__);
  FILE *f = out();
  if (f) {
    void *bt[8];
    int n = backtrace(bt, 8);
    fprintf(f, "SHIM pid=%d gtk_window_maximize\n", (int)getpid());
    fflush(f);
    backtrace_symbols_fd(bt, n, fileno(f));
    fclose(f);
  }
  real(window);
}
