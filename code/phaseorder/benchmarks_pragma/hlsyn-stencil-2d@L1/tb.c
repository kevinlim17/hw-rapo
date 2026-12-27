#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define stencil stencil_ref
#include "stencil_stencil2d_kernel.c"
#undef stencil
void stencil(int orig[8192], int sol[8192], int filter[9]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static int orig[8192], orig_ref[8192];
static int sol[8192], sol_ref[8192];
static int filter[9], filter_ref[9];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 8192; idx++) ((int *)orig)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 8192; idx++) ((int *)sol)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 9; idx++) ((int *)filter)[idx] = (int)(RND * 255);
  memcpy(orig_ref, orig, sizeof orig);
  memcpy(sol_ref, sol, sizeof sol);
  memcpy(filter_ref, filter, sizeof filter);
  stencil_ref(orig_ref, sol_ref, filter_ref);
  stencil(orig, sol, filter);
  for (idx = 0; idx < 8192; idx++) bad += (idx / 64 < 126 && idx % 64 < 62) && (((int *)sol)[idx] != ((int *)sol_ref)[idx]);
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
