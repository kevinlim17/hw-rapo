#include <stdio.h>
#include <string.h>
/* golden model: same source, compiled natively under another name */
#define bicg bicg_ref
#include "bicg.c"
#undef bicg
void bicg(float A[16][16], float s[16], float q[16], float p[16], float r[16]);
static float A[16][16], A_ref[16][16];
static float s[16], s_ref[16];
static float q[16], q_ref[16];
static float p[16], p_ref[16];
static float r[16], r_ref[16];
int main(void)
{
  int i, j, bad = 0;
  (void)j;
  for (i = 0; i < N; i++) { p[i] = (float)(i % N) / N; r[i] = (float)(i % N) / N; }
  for (i = 0; i < N; i++)
    for (j = 0; j < N; j++) {
      A[i][j] = (float)(i*(j+1) % N) / N;
    }
  memcpy(A_ref, A, sizeof A);
  memcpy(s_ref, s, sizeof s);
  memcpy(q_ref, q, sizeof q);
  memcpy(p_ref, p, sizeof p);
  memcpy(r_ref, r, sizeof r);
  bicg_ref(A_ref, s_ref, q_ref, p_ref, r_ref);
  bicg(A, s, q, p, r);
  for (i = 0; i < N; i++) bad += ((float *)s)[i] != ((float *)s_ref)[i];
  for (i = 0; i < N; i++) bad += ((float *)q)[i] != ((float *)q_ref)[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
