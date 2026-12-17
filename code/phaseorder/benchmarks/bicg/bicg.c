#define N 16
void bicg(float A[16][16], float s[16], float q[16], float p[16], float r[16])
{
  int i, j;
  for (i = 0; i < N; i++)
    s[i] = 0;
  for (i = 0; i < N; i++) {
    q[i] = 0.0f;
    for (j = 0; j < N; j++) {
      s[j] = s[j] + r[i] * A[i][j];
      q[i] = q[i] + A[i][j] * p[j];
    }
  }
}
