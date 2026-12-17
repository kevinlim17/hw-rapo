#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_doitgen kernel_doitgen_ref
#include "doitgen_kernel.c"
#undef kernel_doitgen
void kernel_doitgen(int nr, int nq, int np, double A[25][20][30], double C4[30][30], double sum[30]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double A[25][20][30], A_ref[25][20][30];
static double C4[30][30], C4_ref[30][30];
static double sum[30], sum_ref[30];
int main(void)
{
  int idx, bad = 0;
  int nr = 0;
  int nq = 0;
  int np = 0;
  for (idx = 0; idx < 15000; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 900; idx++) ((double *)C4)[idx] = RND;
  for (idx = 0; idx < 30; idx++) ((double *)sum)[idx] = RND;
  memcpy(A_ref, A, sizeof A);
  memcpy(C4_ref, C4, sizeof C4);
  memcpy(sum_ref, sum, sizeof sum);
  kernel_doitgen_ref(nr, nq, np, A_ref, C4_ref, sum_ref);
  kernel_doitgen(nr, nq, np, A, C4, sum);
  for (idx = 0; idx < 15000; idx++) bad += (((double *)A)[idx] != ((double *)A_ref)[idx] || !isfinite(((double *)A_ref)[idx]));
  for (idx = 0; idx < 30; idx++) bad += (((double *)sum)[idx] != ((double *)sum_ref)[idx] || !isfinite(((double *)sum_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
