#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define spmv spmv_ref
#include "spmv-crs_kernel.c"
#undef spmv
void spmv(double val[1666], int cols[1666], int rowDelimiters[495], double vec[494], double out[494]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double val[1666], val_ref[1666];
static int cols[1666], cols_ref[1666];
static int rowDelimiters[495], rowDelimiters_ref[495];
static double vec[494], vec_ref[494];
static double out[494], out_ref[494];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 1666; idx++) ((double *)val)[idx] = RND;
  for (idx = 0; idx < 1666; idx++) ((int *)cols)[idx] = (int)(RND * 493);
  for (idx = 0; idx < 495; idx++) ((int *)rowDelimiters)[idx] = idx * 1666 / 494;
  for (idx = 0; idx < 494; idx++) ((double *)vec)[idx] = RND;
  for (idx = 0; idx < 494; idx++) ((double *)out)[idx] = RND;
  memcpy(val_ref, val, sizeof val);
  memcpy(cols_ref, cols, sizeof cols);
  memcpy(rowDelimiters_ref, rowDelimiters, sizeof rowDelimiters);
  memcpy(vec_ref, vec, sizeof vec);
  memcpy(out_ref, out, sizeof out);
  spmv_ref(val_ref, cols_ref, rowDelimiters_ref, vec_ref, out_ref);
  spmv(val, cols, rowDelimiters, vec, out);
  for (idx = 0; idx < 494; idx++) bad += (((double *)out)[idx] != ((double *)out_ref)[idx] || !isfinite(((double *)out_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
