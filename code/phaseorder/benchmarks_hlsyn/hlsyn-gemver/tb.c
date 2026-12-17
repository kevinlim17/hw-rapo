#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_gemver kernel_gemver_ref
#include "gemver_kernel.c"
#undef kernel_gemver
void kernel_gemver(int n, double alpha, double beta, double A[120][120], double u1[120], double v1[120], double u2[120], double v2[120], double w[120], double x[120], double y[120], double z[120]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[120][120], A_ref[120][120];
static double u1[120], u1_ref[120];
static double v1[120], v1_ref[120];
static double u2[120], u2_ref[120];
static double v2[120], v2_ref[120];
static double w[120], w_ref[120];
static double x[120], x_ref[120];
static double y[120], y_ref[120];
static double z[120], z_ref[120];
int main(void)
{
  int idx, bad = 0;
  int n = 0;
  double alpha = 1.5;
  double beta = 1.2;
  for (idx = 0; idx < 14400; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)u1)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)v1)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)u2)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)v2)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)w)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)x)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)y)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)z)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(u1_ref, u1, sizeof u1);
  memcpy(v1_ref, v1, sizeof v1);
  memcpy(u2_ref, u2, sizeof u2);
  memcpy(v2_ref, v2, sizeof v2);
  memcpy(w_ref, w, sizeof w);
  memcpy(x_ref, x, sizeof x);
  memcpy(y_ref, y, sizeof y);
  memcpy(z_ref, z, sizeof z);
  kernel_gemver_ref(n, alpha, beta, A_ref, u1_ref, v1_ref, u2_ref, v2_ref, w_ref, x_ref, y_ref, z_ref);
  kernel_gemver(n, alpha, beta, A, u1, v1, u2, v2, w, x, y, z);
  for (idx = 0; idx < 14400; idx++) bad += (((double *)A)[idx] != ((double *)A_ref)[idx] || !isfinite(((double *)A_ref)[idx]));
  for (idx = 0; idx < 120; idx++) bad += (((double *)w)[idx] != ((double *)w_ref)[idx] || !isfinite(((double *)w_ref)[idx]));
  for (idx = 0; idx < 120; idx++) bad += (((double *)x)[idx] != ((double *)x_ref)[idx] || !isfinite(((double *)x_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
