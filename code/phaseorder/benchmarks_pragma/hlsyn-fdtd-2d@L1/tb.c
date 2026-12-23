#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_fdtd_2d kernel_fdtd_2d_ref
#include "fdtd-2d_kernel.c"
#undef kernel_fdtd_2d
void kernel_fdtd_2d(int tmax, int nx, int ny, double ex[60][80], double ey[60][80], double hz[60][80], double _fict_[40]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double ex[60][80], ex_ref[60][80];
static double ey[60][80], ey_ref[60][80];
static double hz[60][80], hz_ref[60][80];
static double _fict_[40], _fict__ref[40];
int main(void)
{
  int idx, bad = 0;
  int tmax = 0;
  int nx = 0;
  int ny = 0;
  for (idx = 0; idx < 4800; idx++) ((double *)ex)[idx] = RND;
  for (idx = 0; idx < 4800; idx++) ((double *)ey)[idx] = RND;
  for (idx = 0; idx < 4800; idx++) ((double *)hz)[idx] = RND;
  for (idx = 0; idx < 40; idx++) ((double *)_fict_)[idx] = RND;
  memcpy(ex_ref, ex, sizeof ex);
  memcpy(ey_ref, ey, sizeof ey);
  memcpy(hz_ref, hz, sizeof hz);
  memcpy(_fict__ref, _fict_, sizeof _fict_);
  kernel_fdtd_2d_ref(tmax, nx, ny, ex_ref, ey_ref, hz_ref, _fict__ref);
  kernel_fdtd_2d(tmax, nx, ny, ex, ey, hz, _fict_);
  for (idx = 0; idx < 4800; idx++) bad += (((double *)ex)[idx] != ((double *)ex_ref)[idx] || !isfinite(((double *)ex_ref)[idx]));
  for (idx = 0; idx < 4800; idx++) bad += (((double *)ey)[idx] != ((double *)ey_ref)[idx] || !isfinite(((double *)ey_ref)[idx]));
  for (idx = 0; idx < 4800; idx++) bad += (((double *)hz)[idx] != ((double *)hz_ref)[idx] || !isfinite(((double *)hz_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
