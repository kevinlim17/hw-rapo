#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_bicg kernel_bicg_ref
#include "bicg_kernel.c"
#undef kernel_bicg
void kernel_bicg(int m, int n, double A[124][116], double s[116], double q[124], double p[116], double r[124]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[124][116], A_ref[124][116];
static double s[116], s_ref[116];
static double q[124], q_ref[124];
static double p[116], p_ref[116];
static double r[124], r_ref[124];
int main(void)
{
  int idx, bad = 0;
  int m = 0;
  int n = 0;
  for (idx = 0; idx < 14384; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 116; idx++) ((double *)s)[idx] = RND;
  for (idx = 0; idx < 124; idx++) ((double *)q)[idx] = RND;
  for (idx = 0; idx < 116; idx++) ((double *)p)[idx] = RND;
  for (idx = 0; idx < 124; idx++) ((double *)r)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(s_ref, s, sizeof s);
  memcpy(q_ref, q, sizeof q);
  memcpy(p_ref, p, sizeof p);
  memcpy(r_ref, r, sizeof r);
  kernel_bicg_ref(m, n, A_ref, s_ref, q_ref, p_ref, r_ref);
  kernel_bicg(m, n, A, s, q, p, r);
  for (idx = 0; idx < 116; idx++) bad += (((double *)s)[idx] != ((double *)s_ref)[idx] || !isfinite(((double *)s_ref)[idx]));
  for (idx = 0; idx < 124; idx++) bad += (((double *)q)[idx] != ((double *)q_ref)[idx] || !isfinite(((double *)q_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
