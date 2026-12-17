#define N 16
void gemm(float alpha, float beta, float C[16][16], float A[16][16], float B[16][16])
{
  int i, j, k;
  for (i = 0; i < N; i++) {
    for (j = 0; j < N; j++)
      C[i][j] *= beta;
    for (k = 0; k < N; k++) {
      for (j = 0; j < N; j++)
        C[i][j] += alpha * A[i][k] * B[k][j];
    }
  }
}
