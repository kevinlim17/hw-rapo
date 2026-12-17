#define N 16
void atax(float A[16][16], float x[16], float y[16])
{
  int i, j;
  float tmp[N];
  for (i = 0; i < N; i++)
    y[i] = 0;
  for (i = 0; i < N; i++) {
    tmp[i] = 0.0f;
    for (j = 0; j < N; j++)
      tmp[i] = tmp[i] + A[i][j] * x[j];
    for (j = 0; j < N; j++)
      y[j] = y[j] + A[i][j] * tmp[i];
  }
}
