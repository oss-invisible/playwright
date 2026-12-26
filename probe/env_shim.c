/* PROBE, never merged. LD_PRELOAD under stock Firefox on Linux: writes a line for every setenv/putenv that adds a NEW name (glibc
   before 2.41 then moves environ under a concurrent reader inside libc), with the calling thread, the names of every thread alive
   at that instant and the stack. The names of the variables only, never their values. mozglue's env interposer (bug 1752703) calls
   the real setenv/putenv with RTLD_NEXT, so these calls arrive here. */
#define _GNU_SOURCE
#include <dirent.h>
#include <dlfcn.h>
#include <execinfo.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>

extern char** environ;

static char out_path[512];
static char kind[16] = "parent";

static int read_small(const char* path, char* buf, size_t size) {
  int fd = open(path, O_RDONLY);
  if (fd < 0) return 0;
  ssize_t n = read(fd, buf, size - 1);
  close(fd);
  if (n < 0) n = 0;
  buf[n] = 0;
  return (int)n;
}

__attribute__((constructor)) static void envshim_init(void) {
  for (char** e = environ; e && *e; e++)
    if (!strncmp(*e, "ENVSHIM_OUT=", 12)) snprintf(out_path, sizeof(out_path), "%s", *e + 12);
  char line[4096];
  int n = read_small("/proc/self/cmdline", line, sizeof(line));
  for (int i = 0; i < n; i += (int)strlen(line + i) + 1)
    if (!strcmp(line + i, "-contentproc")) strcpy(kind, "child");
  void* frames[4];
  backtrace(frames, 4); /* loads libgcc_s now: the first backtrace() may dlopen it */
}

static void threads_into(char* out, size_t size) {
  size_t used = 0;
  DIR* dir = opendir("/proc/self/task");
  if (!dir) return;
  struct dirent* ent;
  while ((ent = readdir(dir))) {
    if (ent->d_name[0] == '.') continue;
    char path[64], comm[64];
    snprintf(path, sizeof(path), "/proc/self/task/%s/comm", ent->d_name);
    if (!read_small(path, comm, sizeof(comm))) continue;
    comm[strcspn(comm, "\n")] = 0;
    int w = snprintf(out + used, size - used, "%s%s", used ? "|" : "", comm);
    if (w < 0 || (size_t)w >= size - used) break;
    used += w;
  }
  closedir(dir);
}

static void note(const char* func, const char* name, size_t len) {
  if (!out_path[0] || !environ) return;
  for (char** e = environ; *e; e++)
    if (!strncmp(*e, name, len) && (*e)[len] == '=') return; /* an existing name: environ does not move */
  static __thread char line[8192];
  char threads[6000] = "", comm[64] = "", path[64];
  snprintf(path, sizeof(path), "/proc/self/task/%ld/comm", (long)syscall(SYS_gettid));
  read_small(path, comm, sizeof(comm));
  comm[strcspn(comm, "\n")] = 0;
  threads_into(threads, sizeof(threads));
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  int w = snprintf(line, sizeof(line), "ADD\t%ld.%03ld\t%d\t%s\t%s\t%s\t%.*s\t%s\n", (long)now.tv_sec, now.tv_nsec / 1000000,
                   (int)getpid(), kind, comm, func, (int)len, name, threads);
  int fd = open(out_path, O_WRONLY | O_APPEND | O_CREAT, 0600);
  if (fd < 0) return;
  if (w > 0 && write(fd, line, (size_t)w < sizeof(line) ? (size_t)w : sizeof(line) - 1) < 0) {
  }
  void* frames[24];
  int n = backtrace(frames, 24);
  backtrace_symbols_fd(frames, n, fd);
  close(fd);
}

int setenv(const char* name, const char* value, int replace) {
  static int (*real)(const char*, const char*, int);
  if (!real) real = (int (*)(const char*, const char*, int))dlsym(RTLD_NEXT, "setenv");
  if (name) note("setenv", name, strlen(name));
  return real(name, value, replace);
}

int putenv(char* string) {
  static int (*real)(char*);
  if (!real) real = (int (*)(char*))dlsym(RTLD_NEXT, "putenv");
  const char* eq = string ? strchr(string, '=') : NULL;
  if (eq) note("putenv", string, (size_t)(eq - string));
  return real(string);
}
