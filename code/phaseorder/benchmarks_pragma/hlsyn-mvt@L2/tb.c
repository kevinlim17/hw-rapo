#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_mvt kernel_mvt_ref
#include "mvt_kernel.c"
#undef kernel_mvt
void kernel_mvt(double x1[120], double x2[120], double y_1[120], double y_2[120], double A[120][120]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double x1[120], x1_ref[120];
static double x2[120], x2_ref[120];
static double y_1[120], y_1_ref[120];
static double y_2[120], y_2_ref[120];
static double A[120][120], A_ref[120][120];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 120; idx++) ((double *)x1)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)x2)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)y_1)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)y_2)[idx] = RND;
  for (idx = 0; idx < 14400; idx++) ((double *)A)[idx] = RND;
  memcpy(x1_ref, x1, sizeof x1);
  memcpy(x2_ref, x2, sizeof x2);
  memcpy(y_1_ref, y_1, sizeof y_1);
  memcpy(y_2_ref, y_2, sizeof y_2);
  memcpy(A_ref, A, sizeof A);
  kernel_mvt_ref(x1_ref, x2_ref, y_1_ref, y_2_ref, A_ref);
  kernel_mvt(x1, x2, y_1, y_2, A);
  for (idx = 0; idx < 120; idx++) bad += (((double *)x1)[idx] != ((double *)x1_ref)[idx] || !isfinite(((double *)x1_ref)[idx]));
  for (idx = 0; idx < 120; idx++) bad += (((double *)x2)[idx] != ((double *)x2_ref)[idx] || !isfinite(((double *)x2_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
