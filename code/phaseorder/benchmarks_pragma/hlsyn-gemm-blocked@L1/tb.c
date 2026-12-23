#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define bbgemm bbgemm_ref
#include "gemm-blocked_kernel.c"
#undef bbgemm
void bbgemm(double m1[4096], double m2[4096], double prod[4096]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double m1[4096], m1_ref[4096];
static double m2[4096], m2_ref[4096];
static double prod[4096], prod_ref[4096];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 4096; idx++) ((double *)m1)[idx] = RND;
  for (idx = 0; idx < 4096; idx++) ((double *)m2)[idx] = RND;
  for (idx = 0; idx < 4096; idx++) ((double *)prod)[idx] = RND;
  memcpy(m1_ref, m1, sizeof m1);
  memcpy(m2_ref, m2, sizeof m2);
  memcpy(prod_ref, prod, sizeof prod);
  bbgemm_ref(m1_ref, m2_ref, prod_ref);
  bbgemm(m1, m2, prod);
  for (idx = 0; idx < 4096; idx++) bad += (((double *)prod)[idx] != ((double *)prod_ref)[idx] || !isfinite(((double *)prod_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
