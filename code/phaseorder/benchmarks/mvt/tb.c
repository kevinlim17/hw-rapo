#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define mvt mvt_ref
#include "mvt.c"
#undef mvt
void mvt(float x1[16], float x2[16], float y_1[16], float y_2[16], float A[16][16]);
static float x1[16], x1_ref[16];
static float x2[16], x2_ref[16];
static float y_1[16], y_1_ref[16];
static float y_2[16], y_2_ref[16];
static float A[16][16], A_ref[16][16];
int main(void)
{
  int i, j, bad = 0;
  (void)j;
  for (i = 0; i < N; i++) {
    x1[i] = (float)(i % N) / N;
    x2[i] = (float)((i + 1) % N) / N;
    y_1[i] = (float)((i + 3) % N) / N;
    y_2[i] = (float)((i + 4) % N) / N;
  }
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      A[i][j] = (float)(i*j % N) / N;
    }
  memcpy(x1_ref, x1, sizeof x1);
  memcpy(x2_ref, x2, sizeof x2);
  memcpy(y_1_ref, y_1, sizeof y_1);
  memcpy(y_2_ref, y_2, sizeof y_2);
  memcpy(A_ref, A, sizeof A);
  mvt_ref(x1_ref, x2_ref, y_1_ref, y_2_ref, A_ref);
  mvt(x1, x2, y_1, y_2, A);
  for (i = 0; i < N; i++) bad += ((float *)x1)[i] != ((float *)x1_ref)[i];
  for (i = 0; i < N; i++) bad += ((float *)x2)[i] != ((float *)x2_ref)[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
