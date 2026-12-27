#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_2mm kernel_2mm_ref
#include "2mm_kernel.c"
#undef kernel_2mm
void kernel_2mm(int ni, int nj, int nk, int nl, double alpha, double beta, double tmp[40][50], double A[40][70], double B[70][50], double C[50][80], double D[40][80]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double tmp[40][50], tmp_ref[40][50];
static double A[40][70], A_ref[40][70];
static double B[70][50], B_ref[70][50];
static double C[50][80], C_ref[50][80];
static double D[40][80], D_ref[40][80];
int main(void)
{
  int idx, bad = 0;
  int ni = 0;
  int nj = 0;
  int nk = 0;
  int nl = 0;
  double alpha = 1.5;
  double beta = 1.2;
  for (idx = 0; idx < 2000; idx++) ((double *)tmp)[idx] = RND;
  for (idx = 0; idx < 2800; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 3500; idx++) ((double *)B)[idx] = RND;
  for (idx = 0; idx < 4000; idx++) ((double *)C)[idx] = RND;
  for (idx = 0; idx < 3200; idx++) ((double *)D)[idx] = RND;
  memcpy(tmp_ref, tmp, sizeof tmp);
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  memcpy(C_ref, C, sizeof C);
  memcpy(D_ref, D, sizeof D);
  kernel_2mm_ref(ni, nj, nk, nl, alpha, beta, tmp_ref, A_ref, B_ref, C_ref, D_ref);
  kernel_2mm(ni, nj, nk, nl, alpha, beta, tmp, A, B, C, D);
  for (idx = 0; idx < 2000; idx++) bad += (((double *)tmp)[idx] != ((double *)tmp_ref)[idx] || !isfinite(((double *)tmp_ref)[idx]));
  for (idx = 0; idx < 3200; idx++) bad += (((double *)D)[idx] != ((double *)D_ref)[idx] || !isfinite(((double *)D_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
