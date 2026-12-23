#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define needwun needwun_ref
#include "nw_kernel.c"
#undef needwun
void needwun(char SEQA[128], char SEQB[128], char alignedA[256], char alignedB[256], int M[16641], char ptr[16641]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static char SEQA[128], SEQA_ref[128];
static char SEQB[128], SEQB_ref[128];
static char alignedA[256], alignedA_ref[256];
static char alignedB[256], alignedB_ref[256];
static int M[16641], M_ref[16641];
static char ptr[16641], ptr_ref[16641];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 128; idx++) ((char *)SEQA)[idx] = "ACGT"[(int)(RND * 3.99)];
  for (idx = 0; idx < 128; idx++) ((char *)SEQB)[idx] = "ACGT"[(int)(RND * 3.99)];
  for (idx = 0; idx < 256; idx++) ((char *)alignedA)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 256; idx++) ((char *)alignedB)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 16641; idx++) ((int *)M)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 16641; idx++) ((char *)ptr)[idx] = (int)(RND * 255);
  memcpy(SEQA_ref, SEQA, sizeof SEQA);
  memcpy(SEQB_ref, SEQB, sizeof SEQB);
  memcpy(alignedA_ref, alignedA, sizeof alignedA);
  memcpy(alignedB_ref, alignedB, sizeof alignedB);
  memcpy(M_ref, M, sizeof M);
  memcpy(ptr_ref, ptr, sizeof ptr);
  needwun_ref(SEQA_ref, SEQB_ref, alignedA_ref, alignedB_ref, M_ref, ptr_ref);
  needwun(SEQA, SEQB, alignedA, alignedB, M, ptr);
  for (idx = 0; idx < 16641; idx++) bad += (((int *)M)[idx] != ((int *)M_ref)[idx]);
  for (idx = 0; idx < 16641; idx++) bad += (idx / 129 >= 1 && idx % 129 >= 1) && (((char *)ptr)[idx] != ((char *)ptr_ref)[idx]);
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
