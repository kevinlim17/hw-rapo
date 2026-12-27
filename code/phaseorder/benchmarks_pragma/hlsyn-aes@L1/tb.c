#include <stdio.h>
#include <string.h>
#include <math.h>
/* golden model: same source, compiled natively under another name */
#define sbox sbox_ref
#define aes256_encrypt_ecb aes256_encrypt_ecb_ref
#include "aes_kernel.c"
#undef aes256_encrypt_ecb
#undef sbox
void aes256_encrypt_ecb(aes256_context * ctx, unsigned char k[32], unsigned char buf[16]);
static unsigned seed = 1;
static double rnd(void) { seed = seed * 1103515245u + 12345u; return ((seed >> 16 & 0x7fff) + 1) / 32768.0; }
#define RND rnd()
static aes256_context ctx, ctx_ref;
static unsigned char k[32], k_ref[32];
static unsigned char buf[16], buf_ref[16];
int main(void)
{
  int idx, bad = 0;
  for (idx = 0; idx < 32; idx++) ((unsigned char *)k)[idx] = (int)(RND * 255);
  for (idx = 0; idx < 16; idx++) ((unsigned char *)buf)[idx] = (int)(RND * 255);
  memcpy(k_ref, k, sizeof k);
  memcpy(buf_ref, buf, sizeof buf);
  aes256_encrypt_ecb_ref(&ctx_ref, k_ref, buf_ref);
  aes256_encrypt_ecb(&ctx, k, buf);
  for (idx = 0; idx < 32; idx++) bad += ctx.key[idx] != ctx_ref.key[idx];
  for (idx = 0; idx < 32; idx++) bad += ctx.enckey[idx] != ctx_ref.enckey[idx];
  for (idx = 0; idx < 32; idx++) bad += ctx.deckey[idx] != ctx_ref.deckey[idx];
  for (idx = 0; idx < 16; idx++) bad += (((unsigned char *)buf)[idx] != ((unsigned char *)buf_ref)[idx]);
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
