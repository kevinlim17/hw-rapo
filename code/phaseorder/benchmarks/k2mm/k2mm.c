#define N 16
void k2mm(float alpha, float beta, float A[16][16], float B[16][16], float C[16][16], float D[16][16])
{
  int i, j, k;
  float tmp[N][N];
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      tmp[i][j] = 0.0f;
      for (k = 0; k < N; ++k)
        tmp[i][j] += alpha * A[i][k] * B[k][j];
    }
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      D[i][j] *= beta;
      for (k = 0; k < N; ++k)
        D[i][j] += tmp[i][k] * C[k][j];
    }
}
