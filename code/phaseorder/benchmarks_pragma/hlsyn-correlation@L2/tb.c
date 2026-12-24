#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_correlation kernel_correlation_ref
#include "correlation_kernel.c"
#undef kernel_correlation
void kernel_correlation(double float_n, double data[100][80], double corr[80][80], double mean[80], double stddev[80]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double data[100][80], data_ref[100][80];
static double corr[80][80], corr_ref[80][80];
static double mean[80], mean_ref[80];
static double stddev[80], stddev_ref[80];
int main(void)
{
  int idx, bad = 0;
  double float_n = 100.0;
  for (idx = 0; idx < 8000; idx++) ((double *)data)[idx] = RND;
  for (idx = 0; idx < 6400; idx++) ((double *)corr)[idx] = RND;
  for (idx = 0; idx < 80; idx++) ((double *)mean)[idx] = RND;
  for (idx = 0; idx < 80; idx++) ((double *)stddev)[idx] = RND;
  memcpy(data_ref, data, sizeof data);
  memcpy(corr_ref, corr, sizeof corr);
  memcpy(mean_ref, mean, sizeof mean);
  memcpy(stddev_ref, stddev, sizeof stddev);
  kernel_correlation_ref(float_n, data_ref, corr_ref, mean_ref, stddev_ref);
  kernel_correlation(float_n, data, corr, mean, stddev);
  for (idx = 0; idx < 8000; idx++) bad += (((double *)data)[idx] != ((double *)data_ref)[idx] || !isfinite(((double *)data_ref)[idx]));
  for (idx = 0; idx < 6400; idx++) bad += (((double *)corr)[idx] != ((double *)corr_ref)[idx] || !isfinite(((double *)corr_ref)[idx]));
  for (idx = 0; idx < 80; idx++) bad += (((double *)mean)[idx] != ((double *)mean_ref)[idx] || !isfinite(((double *)mean_ref)[idx]));
  for (idx = 0; idx < 80; idx++) bad += (((double *)stddev)[idx] != ((double *)stddev_ref)[idx] || !isfinite(((double *)stddev_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
