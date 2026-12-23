#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define ellpack ellpack_ref
#include "spmv-ellpack_kernel.c"
#undef ellpack
void ellpack(double nzval[4940], int cols[4940], double vec[494], double out[494]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double nzval[4940], nzval_ref[4940];
static int cols[4940], cols_ref[4940];
static double vec[494], vec_ref[494];
static double out[494], out_ref[494];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 4940; idx++) ((double *)nzval)[idx] = RND;
  for (idx = 0; idx < 4940; idx++) ((int *)cols)[idx] = (int)(RND * 493);
  for (idx = 0; idx < 494; idx++) ((double *)vec)[idx] = RND;
  for (idx = 0; idx < 494; idx++) ((double *)out)[idx] = RND;
  memcpy(nzval_ref, nzval, sizeof nzval);
  memcpy(cols_ref, cols, sizeof cols);
  memcpy(vec_ref, vec, sizeof vec);
  memcpy(out_ref, out, sizeof out);
  ellpack_ref(nzval_ref, cols_ref, vec_ref, out_ref);
  ellpack(nzval, cols, vec, out);
  for (idx = 0; idx < 494; idx++) bad += (((double *)out)[idx] != ((double *)out_ref)[idx] || !isfinite(((double *)out_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
