#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_atax kernel_atax_ref
#include "atax_kernel.c"
#undef kernel_atax
void kernel_atax(int m, int n, double A[116][124], double x[124], double y[124], double tmp[116]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[116][124], A_ref[116][124];
static double x[124], x_ref[124];
static double y[124], y_ref[124];
static double tmp[116], tmp_ref[116];
int main(void)
{
  int idx, bad = 0;
  int m = 0;
  int n = 0;
  for (idx = 0; idx < 14384; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 124; idx++) ((double *)x)[idx] = RND;
  for (idx = 0; idx < 124; idx++) ((double *)y)[idx] = RND;
  for (idx = 0; idx < 116; idx++) ((double *)tmp)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(x_ref, x, sizeof x);
  memcpy(y_ref, y, sizeof y);
  memcpy(tmp_ref, tmp, sizeof tmp);
  kernel_atax_ref(m, n, A_ref, x_ref, y_ref, tmp_ref);
  kernel_atax(m, n, A, x, y, tmp);
  for (idx = 0; idx < 124; idx++) bad += (((double *)y)[idx] != ((double *)y_ref)[idx] || !isfinite(((double *)y_ref)[idx]));
  for (idx = 0; idx < 116; idx++) bad += (((double *)tmp)[idx] != ((double *)tmp_ref)[idx] || !isfinite(((double *)tmp_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
