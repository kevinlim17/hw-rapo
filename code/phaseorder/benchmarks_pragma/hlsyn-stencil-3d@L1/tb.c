#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define stencil3d stencil3d_ref
#include "stencil-3d_kernel.c"
#undef stencil3d
void stencil3d(long C0, long C1, long orig[39304], long sol[39304]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static long orig[39304], orig_ref[39304];
static long sol[39304], sol_ref[39304];
int main(void)
{
  int idx, bad = 0;
  long C0 = 2;
  long C1 = 3;
  for (idx = 0; idx < 39304; idx++) ((long *)orig)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 39304; idx++) ((long *)sol)[idx] = (int)(RND * 255);
  memcpy(orig_ref, orig, sizeof orig);
  memcpy(sol_ref, sol, sizeof sol);
  stencil3d_ref(C0, C1, orig_ref, sol_ref);
  stencil3d(C0, C1, orig, sol);
  for (idx = 0; idx < 39304; idx++) bad += (idx / 1156 >= 1 && idx / 1156 <= 32 && idx / 34 % 34 >= 1 && idx / 34 % 34 <= 32 && idx % 34 >= 1 && idx % 34 <= 32) && (((long *)sol)[idx] != ((long *)sol_ref)[idx]);
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
