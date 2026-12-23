#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_symm kernel_symm_ref
#include "symm-opt_kernel.c"
#undef kernel_symm
void kernel_symm(double alpha, double beta, double C[60][80], double A[60][60], double B[60][80]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double C[60][80], C_ref[60][80];
static double A[60][60], A_ref[60][60];
static double B[60][80], B_ref[60][80];
int main(void)
{
  int idx, bad = 0;
  double alpha = 1.5;
  double beta = 1.2;
  for (idx = 0; idx < 4800; idx++) ((double *)C)[idx] = RND;
  for (idx = 0; idx < 3600; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 4800; idx++) ((double *)B)[idx] = RND;
  memcpy(C_ref, C, sizeof C);
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  kernel_symm_ref(alpha, beta, C_ref, A_ref, B_ref);
  kernel_symm(alpha, beta, C, A, B);
  for (idx = 0; idx < 4800; idx++) bad += (((double *)C)[idx] != ((double *)C_ref)[idx] || !isfinite(((double *)C_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
