#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_jacobi_1d kernel_jacobi_1d_ref
#include "jacobi-1d_kernel.c"
#undef kernel_jacobi_1d
void kernel_jacobi_1d(int tsteps, int n, double A[120], double B[120]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[120], A_ref[120];
static double B[120], B_ref[120];
int main(void)
{
  int idx, bad = 0;
  int tsteps = 0;
  int n = 0;
  for (idx = 0; idx < 120; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 120; idx++) ((double *)B)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  kernel_jacobi_1d_ref(tsteps, n, A_ref, B_ref);
  kernel_jacobi_1d(tsteps, n, A, B);
  for (idx = 0; idx < 120; idx++) bad += (((double *)A)[idx] != ((double *)A_ref)[idx] || !isfinite(((double *)A_ref)[idx]));
  for (idx = 0; idx < 120; idx++) bad += (((double *)B)[idx] != ((double *)B_ref)[idx] || !isfinite(((double *)B_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
