#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_gesummv kernel_gesummv_ref
#include "gesummv_kernel.c"
#undef kernel_gesummv
void kernel_gesummv(int n, double alpha, double beta, double A[90][90], double B[90][90], double tmp[90], double x[90], double y[90]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[90][90], A_ref[90][90];
static double B[90][90], B_ref[90][90];
static double tmp[90], tmp_ref[90];
static double x[90], x_ref[90];
static double y[90], y_ref[90];
int main(void)
{
  int idx, bad = 0;
  int n = 0;
  double alpha = 1.5;
  double beta = 1.2;
  for (idx = 0; idx < 8100; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 8100; idx++) ((double *)B)[idx] = RND;
  for (idx = 0; idx < 90; idx++) ((double *)tmp)[idx] = RND;
  for (idx = 0; idx < 90; idx++) ((double *)x)[idx] = RND;
  for (idx = 0; idx < 90; idx++) ((double *)y)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  memcpy(tmp_ref, tmp, sizeof tmp);
  memcpy(x_ref, x, sizeof x);
  memcpy(y_ref, y, sizeof y);
  kernel_gesummv_ref(n, alpha, beta, A_ref, B_ref, tmp_ref, x_ref, y_ref);
  kernel_gesummv(n, alpha, beta, A, B, tmp, x, y);
  for (idx = 0; idx < 90; idx++) bad += (((double *)tmp)[idx] != ((double *)tmp_ref)[idx] || !isfinite(((double *)tmp_ref)[idx]));
  for (idx = 0; idx < 90; idx++) bad += (((double *)y)[idx] != ((double *)y_ref)[idx] || !isfinite(((double *)y_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
