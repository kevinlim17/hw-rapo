#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define atax atax_ref
#include "atax.c"
#undef atax
void atax(float A[16][16], float x[16], float y[16]);
static float A[16][16], A_ref[16][16];
static float x[16], x_ref[16];
static float y[16], y_ref[16];
int main(void)
{
  int i, j, bad = 0;
  (void)j;
  for (i = 0; i < N; i++) x[i] = 1 + (i / (float)N);
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      A[i][j] = (float)((i+j) % N) / (5*N);
    }
  memcpy(A_ref, A, sizeof A);
  memcpy(x_ref, x, sizeof x);
  memcpy(y_ref, y, sizeof y);
  atax_ref(A_ref, x_ref, y_ref);
  atax(A, x, y);
  for (i = 0; i < N; i++) bad += ((float *)y)[i] != ((float *)y_ref)[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
