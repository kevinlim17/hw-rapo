#include <stdio.h>
void sha(unsigned int digest[5]);
static const unsigned int expect[5] = { 0x006a5a37UL, 0x93dc9485UL, 0x2c412112UL, 0x63f7ba43UL, 0xad73f922UL };
int main(void)
{
  unsigned int d[5];
  int i, bad = 0;
  sha(d);
  for (i = 0; i < 5; i++) bad += d[i] != expect[i];
  printf("mismatches=%d\n", bad);
  return bad != 0;
}
