#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_gemm kernel_gemm_ref
#include "gemm-p_kernel.c"
#undef kernel_gemm
void kernel_gemm(int ni, int nj, int nk, double alpha, double beta, double C[60][70], double A[60][80], double B[80][70]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double C[60][70], C_ref[60][70];
static double A[60][80], A_ref[60][80];
static double B[80][70], B_ref[80][70];
int main(void)
{
  int idx, bad = 0;
  int ni = 0;
  int nj = 0;
  int nk = 0;
  double alpha = 1.5;
  double beta = 1.2;
  for (idx = 0; idx < 4200; idx++) ((double *)C)[idx] = RND;
  for (idx = 0; idx < 4800; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 5600; idx++) ((double *)B)[idx] = RND;
  memcpy(C_ref, C, sizeof C);
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  kernel_gemm_ref(ni, nj, nk, alpha, beta, C_ref, A_ref, B_ref);
  kernel_gemm(ni, nj, nk, alpha, beta, C, A, B);
  for (idx = 0; idx < 4200; idx++) bad += (((double *)C)[idx] != ((double *)C_ref)[idx] || !isfinite(((double *)C_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
