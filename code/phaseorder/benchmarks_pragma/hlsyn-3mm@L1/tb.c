#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define kernel_3mm kernel_3mm_ref
#include "3mm_kernel.c"
#undef kernel_3mm
void kernel_3mm(int ni, int nj, int nk, int nl, int nm, double E[40][50], double A[40][60], double B[60][50], double F[50][70], double C[50][80], double D[80][70], double G[40][70]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static double E[40][50], E_ref[40][50];
static double A[40][60], A_ref[40][60];
static double B[60][50], B_ref[60][50];
static double F[50][70], F_ref[50][70];
static double C[50][80], C_ref[50][80];
static double D[80][70], D_ref[80][70];
static double G[40][70], G_ref[40][70];
int main(void)
{
  int idx, bad = 0;
  int ni = 0;
  int nj = 0;
  int nk = 0;
  int nl = 0;
  int nm = 0;
  for (idx = 0; idx < 2000; idx++) ((double *)E)[idx] = RND;
  for (idx = 0; idx < 2400; idx++) ((double *)A)[idx] = RND;
  for (idx = 0; idx < 3000; idx++) ((double *)B)[idx] = RND;
  for (idx = 0; idx < 3500; idx++) ((double *)F)[idx] = RND;
  for (idx = 0; idx < 4000; idx++) ((double *)C)[idx] = RND;
  for (idx = 0; idx < 5600; idx++) ((double *)D)[idx] = RND;
  for (idx = 0; idx < 2800; idx++) ((double *)G)[idx] = RND;
  memcpy(E_ref, E, sizeof E);
  memcpy(A_ref, A, sizeof A);
  memcpy(B_ref, B, sizeof B);
  memcpy(F_ref, F, sizeof F);
  memcpy(C_ref, C, sizeof C);
  memcpy(D_ref, D, sizeof D);
  memcpy(G_ref, G, sizeof G);
  kernel_3mm_ref(ni, nj, nk, nl, nm, E_ref, A_ref, B_ref, F_ref, C_ref, D_ref, G_ref);
  kernel_3mm(ni, nj, nk, nl, nm, E, A, B, F, C, D, G);
  for (idx = 0; idx < 2000; idx++) bad += (((double *)E)[idx] != ((double *)E_ref)[idx] || !isfinite(((double *)E_ref)[idx]));
  for (idx = 0; idx < 3500; idx++) bad += (((double *)F)[idx] != ((double *)F_ref)[idx] || !isfinite(((double *)F_ref)[idx]));
  for (idx = 0; idx < 2800; idx++) bad += (((double *)G)[idx] != ((double *)G_ref)[idx] || !isfinite(((double *)G_ref)[idx]));
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
