#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define md_kernel md_kernel_ref
#include "md_kernel.c"
#undef md_kernel
void md_kernel(double force_x[256], double force_y[256], double force_z[256], double position_x[256], double position_y[256], double position_z[256], int NL[4096]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double force_x[256], force_x_ref[256];
static double force_y[256], force_y_ref[256];
static double force_z[256], force_z_ref[256];
static double position_x[256], position_x_ref[256];
static double position_y[256], position_y_ref[256];
static double position_z[256], position_z_ref[256];
static int NL[4096], NL_ref[4096];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 256; idx++) ((double *)force_x)[idx] = RND;
  for (idx = 0; idx < 256; idx++) ((double *)force_y)[idx] = RND;
  for (idx = 0; idx < 256; idx++) ((double *)force_z)[idx] = RND;
  for (idx = 0; idx < 256; idx++) ((double *)position_x)[idx] = (idx % 8) * 1.5 + 0.5 * RND;
  for (idx = 0; idx < 256; idx++) ((double *)position_y)[idx] = (idx / 8 % 8) * 1.5 + 0.5 * RND;
  for (idx = 0; idx < 256; idx++) ((double *)position_z)[idx] = (idx / 64) * 1.5 + 0.5 * RND;
  for (idx = 0; idx < 4096; idx++) ((int *)NL)[idx] = (idx / 16 + 1 + (idx % 16) * 5) % 256;
  memcpy(force_x_ref, force_x, sizeof force_x);
  memcpy(force_y_ref, force_y, sizeof force_y);
  memcpy(force_z_ref, force_z, sizeof force_z);
  memcpy(position_x_ref, position_x, sizeof position_x);
  memcpy(position_y_ref, position_y, sizeof position_y);
  memcpy(position_z_ref, position_z, sizeof position_z);
  memcpy(NL_ref, NL, sizeof NL);
  md_kernel_ref(force_x_ref, force_y_ref, force_z_ref, position_x_ref, position_y_ref, position_z_ref, NL_ref);
  md_kernel(force_x, force_y, force_z, position_x, position_y, position_z, NL);
  for (idx = 0; idx < 256; idx++) bad += (((double *)force_x)[idx] != ((double *)force_x_ref)[idx] || !isfinite(((double *)force_x_ref)[idx]));
  for (idx = 0; idx < 256; idx++) bad += (((double *)force_y)[idx] != ((double *)force_y_ref)[idx] || !isfinite(((double *)force_y_ref)[idx]));
  for (idx = 0; idx < 256; idx++) bad += (((double *)force_z)[idx] != ((double *)force_z_ref)[idx] || !isfinite(((double *)force_z_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
