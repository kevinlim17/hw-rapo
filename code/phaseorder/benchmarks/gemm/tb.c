#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define gemm gemm_ref
#include "gemm.c"
#undef gemm
void gemm(float alpha, float beta, float C[16][16], float A[16][16], float B[16][16]);
static float C[16][16], C_ref[16][16];
static float A[16][16], A_ref[16][16];
static float B[16][16], B_ref[16][16];
int main(void)
{
  int i, j, bad = 0;
  (void)j;
  float alpha = 1.5f, beta = 1.2f;
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      C[i][j] = (float)((i*j+1) % N) / N;
      A[i][j] = (float)(i*(j+1) % N) / N;
      B[i][j] = (float)(i*(j+2) % N) / N;
    }
  memcpy(C_ref, C, sizeof C);
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  gemm_ref(alpha, beta, C_ref, A_ref, B_ref);
  gemm(alpha, beta, C, A, B);
  for (i = 0; i < N*N; i++) bad += ((float *)C)[i] != ((float *)C_ref)[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
