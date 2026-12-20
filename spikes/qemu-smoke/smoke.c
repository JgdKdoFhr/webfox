/* qemu smoke test: libc, threads, sockets/DNS in the webOS sysroot under qemu-arm */
#include <netdb.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <sys/utsname.h>
static void *worker(void *a) { return (void *)(long)(strlen((char *)a)); }
int main(void) {
  struct utsname u; uname(&u);
  pthread_t t; void *r; pthread_create(&t, NULL, worker, "thread-ok"); pthread_join(t, &r);
  struct addrinfo *ai = NULL; int rc = getaddrinfo("mozilla.org", "443", NULL, &ai);
  printf("arch=%s threads=%ld dns=%s\n", u.machine, (long)r, rc == 0 ? "ok" : gai_strerror(rc));
  if (ai) freeaddrinfo(ai);
  return 0;
}
