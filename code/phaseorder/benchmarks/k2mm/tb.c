#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define k2mm k2mm_ref
#include "k2mm.c"
#undef k2mm
void k2mm(float alpha, float beta, float A[16][16], float B[16][16], float C[16][16], float D[16][16]);
static float A[16][16], A_ref[16][16];
static float B[16][16], B_ref[16][16];
static float C[16][16], C_ref[16][16];
static float D[16][16], D_ref[16][16];
int main(void)
{
  int i, j, bad = 0;
  (void)j;
  float alpha = 1.5f, beta = 1.2f;
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      A[i][j] = (float)((i*j+1) % N) / N;
      B[i][j] = (float)(i*(j+1) % N) / N;
      C[i][j] = (float)((i*(j+3)+1) % N) / N;
      D[i][j] = (float)(i*(j+2) % N) / N;
    }
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  memcpy(C_ref, C, sizeof C);
  memcpy(D_ref, D, sizeof D);
  k2mm_ref(alpha, beta, A_ref, B_ref, C_ref, D_ref);
  k2mm(alpha, beta, A, B, C, D);
  for (i = 0; i < N*N; i++) bad += ((float *)D)[i] != ((float *)D_ref)[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
