#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_trmm kernel_trmm_ref
#include "trmm-opt_kernel.c"
#undef kernel_trmm
void kernel_trmm(double alpha, double A[60][60], double B[60][80]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[60][60], A_ref[60][60];
static double B[60][80], B_ref[60][80];
int main(void)
{
  int idx, bad = 0;
  double alpha = 1.5;
  for (idx = 0; idx < 3600; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 4800; idx++) ((double *)B)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  kernel_trmm_ref(alpha, A_ref, B_ref);
  kernel_trmm(alpha, A, B);
  for (idx = 0; idx < 4800; idx++) bad += (((double *)B)[idx] != ((double *)B_ref)[idx] || !isfinite(((double *)B_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
