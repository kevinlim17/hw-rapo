#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_heat_3d kernel_heat_3d_ref
#include "heat-3d_kernel.c"
#undef kernel_heat_3d
void kernel_heat_3d(int tsteps, int n, double A[20][20][20], double B[20][20][20]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[20][20][20], A_ref[20][20][20];
static double B[20][20][20], B_ref[20][20][20];
int main(void)
{
  int idx, bad = 0;
  int tsteps = 0;
  int n = 0;
  for (idx = 0; idx < 8000; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 8000; idx++) ((double *)B)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  kernel_heat_3d_ref(tsteps, n, A_ref, B_ref);
  kernel_heat_3d(tsteps, n, A, B);
  for (idx = 0; idx < 8000; idx++) bad += (((double *)A)[idx] != ((double *)A_ref)[idx] || !isfinite(((double *)A_ref)[idx]));
  for (idx = 0; idx < 8000; idx++) bad += (((double *)B)[idx] != ((double *)B_ref)[idx] || !isfinite(((double *)B_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
