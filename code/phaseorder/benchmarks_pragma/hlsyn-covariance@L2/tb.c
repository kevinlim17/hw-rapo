#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_covariance kernel_covariance_ref
#include "covariance_kernel.c"
#undef kernel_covariance
void kernel_covariance(int m, int n, double float_n, double data[100][80], double cov[80][80], double mean[80]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double data[100][80], data_ref[100][80];
static double cov[80][80], cov_ref[80][80];
static double mean[80], mean_ref[80];
int main(void)
{
  int idx, bad = 0;
  int m = 0;
  int n = 0;
  double float_n = 100.0;
  for (idx = 0; idx < 8000; idx++) ((double *)data)[idx] = RND;
  for (idx = 0; idx < 6400; idx++) ((double *)cov)[idx] = RND;
  for (idx = 0; idx < 80; idx++) ((double *)mean)[idx] = RND;
  memcpy(data_ref, data, sizeof data);
  memcpy(cov_ref, cov, sizeof cov);
  memcpy(mean_ref, mean, sizeof mean);
  kernel_covariance_ref(m, n, float_n, data_ref, cov_ref, mean_ref);
  kernel_covariance(m, n, float_n, data, cov, mean);
  for (idx = 0; idx < 8000; idx++) bad += (((double *)data)[idx] != ((double *)data_ref)[idx] || !isfinite(((double *)data_ref)[idx]));
  for (idx = 0; idx < 6400; idx++) bad += (((double *)cov)[idx] != ((double *)cov_ref)[idx] || !isfinite(((double *)cov_ref)[idx]));
  for (idx = 0; idx < 80; idx++) bad += (((double *)mean)[idx] != ((double *)mean_ref)[idx] || !isfinite(((double *)mean_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
