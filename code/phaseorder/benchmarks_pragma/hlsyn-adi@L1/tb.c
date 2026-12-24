#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_adi kernel_adi_ref
#include "adi_kernel.c"
#undef kernel_adi
void kernel_adi(int tsteps, int n, double u[60][60], double v[60][60], double p[60][60], double q[60][60]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double u[60][60], u_ref[60][60];
static double v[60][60], v_ref[60][60];
static double p[60][60], p_ref[60][60];
static double q[60][60], q_ref[60][60];
int main(void)
{
  int idx, bad = 0;
  int tsteps = 0;
  int n = 0;
  for (idx = 0; idx < 3600; idx++) ((double *)u)[idx] = RND;
  for (idx = 0; idx < 3600; idx++) ((double *)v)[idx] = RND;
  for (idx = 0; idx < 3600; idx++) ((double *)p)[idx] = RND;
  for (idx = 0; idx < 3600; idx++) ((double *)q)[idx] = RND;
  memcpy(u_ref, u, sizeof u);
  memcpy(v_ref, v, sizeof v);
  memcpy(p_ref, p, sizeof p);
  memcpy(q_ref, q, sizeof q);
  kernel_adi_ref(tsteps, n, u_ref, v_ref, p_ref, q_ref);
  kernel_adi(tsteps, n, u, v, p, q);
  for (idx = 0; idx < 3600; idx++) bad += (((double *)u)[idx] != ((double *)u_ref)[idx] || !isfinite(((double *)u_ref)[idx]));
  for (idx = 0; idx < 3600; idx++) bad += (((double *)v)[idx] != ((double *)v_ref)[idx] || !isfinite(((double *)v_ref)[idx]));
  for (idx = 0; idx < 3600; idx++) bad += (((double *)p)[idx] != ((double *)p_ref)[idx] || !isfinite(((double *)p_ref)[idx]));
  for (idx = 0; idx < 3600; idx++) bad += (((double *)q)[idx] != ((double *)q_ref)[idx] || !isfinite(((double *)q_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
