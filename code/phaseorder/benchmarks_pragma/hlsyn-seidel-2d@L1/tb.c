#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_seidel_2d kernel_seidel_2d_ref
#include "seidel-2d_kernel.c"
#undef kernel_seidel_2d
void kernel_seidel_2d(int tsteps, int n, double A[120][120]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[120][120], A_ref[120][120];
int main(void)
{
  int idx, bad = 0;
  int tsteps = 0;
  int n = 0;
  for (idx = 0; idx < 14400; idx++) ((double *)A)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  kernel_seidel_2d_ref(tsteps, n, A_ref);
  kernel_seidel_2d(tsteps, n, A);
  for (idx = 0; idx < 14400; idx++) bad += (((double *)A)[idx] != ((double *)A_ref)[idx] || !isfinite(((double *)A_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
